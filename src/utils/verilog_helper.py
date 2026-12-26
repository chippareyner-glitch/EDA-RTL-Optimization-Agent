"""Source-level interface checks for self-contained Verilog modules.

Packed ranges are compared symbolically. Elaboration and behavioral checks are
left to Yosys, so an unrecognized declaration must never become a guessed width.
"""

from dataclasses import dataclass
import os
from pathlib import Path
import re
import shutil
import subprocess


IDENT = r"[A-Za-z_][A-Za-z0-9_$]*"
PORT = r"(?:input|output|inout)"


def uncomment(source):
    return re.sub(r"//[^\n]*|/\*.*?\*/", " ", source, flags=re.S)


def top_name(source):
    clean = uncomment(source)
    modules = re.findall(rf"\bmodule\s+({IDENT})\b", clean)
    roots = [name for name in modules if not re.search(
        rf"(?<!module )\b{re.escape(name)}\s+(?:#\s*\([^;]*?\)\s*)?{IDENT}\s*\(", 
        re.sub(rf"\bmodule\s+{re.escape(name)}\b", "", clean))]
    if len(roots) != 1:
        raise ValueError("Cannot infer a unique top module. Supply --top.")
    return roots[0]


def split_fields(text):
    start = depth = 0
    for i, char in enumerate(text):
        if char in "([{":
            depth += 1
        elif char in ")]}":
            depth -= 1
        elif char == "," and depth == 0:
            yield text[start:i].strip()
            start = i + 1
    if text[start:].strip():
        yield text[start:].strip()


@dataclass
class Interface:
    header: str
    declarations: str
    ports: dict
    parameters: dict

    def signature(self):
        return tuple(self.ports.items()), tuple(self.parameters.items())


def interface(source, top):
    if not re.fullmatch(IDENT, top):
        raise ValueError(f"Unsupported top identifier {top!r}")
    clean = uncomment(source)
    match = re.search(rf"\bmodule\s+{re.escape(top)}\b([^;]*);(.*?)\bendmodule\b", clean, re.S)
    if not match:
        raise ValueError(f"Missing module {top}")
    tail, body = match.groups()
    header = clean[match.start():match.start(2)].strip()
    tail = tail.strip()
    declarations = []
    params = {}
    if tail.startswith("#"):
        head = re.match(r"#\s*\(", tail)
        if not head:
            raise ValueError("Unsupported parameter list")
        start = head.end()
        depth = 1
        for end in range(start, len(tail)):
            depth += (tail[end] == "(") - (tail[end] == ")")
            if depth == 0:
                break
        if depth:
            raise ValueError("Unbalanced parameter list")
        param_groups = [tail[start:end]]
        tail = tail[end + 1:].strip()
    else:
        param_groups = []
    for decl in re.finditer(r"\bparameter\b([^;]+);", body):
        declarations.append(decl.group())
        param_groups.append(decl.group(1))
    for group in param_groups:
        kind = ""
        for field in split_fields(group):
            desc, eq, value = field.partition("=")
            m = re.fullmatch(rf"(.*?)\b({IDENT})", desc.strip(), re.S)
            if not m or not eq:
                raise ValueError(f"Unsupported parameter {field}")
            if m[1].strip():
                kind = re.sub(r"\s+", "", re.sub(r"\bparameter\b", "", m[1]))
            params[m[2]] = (kind, re.sub(r"\s+", "", value))
    if not (tail.startswith("(") and tail.endswith(")")):
        raise ValueError("Expected an explicit port list")
    fields = list(split_fields(tail[1:-1]))
    ports = {}

    def add(fields):
        direction = shape = None
        for field in fields:
            m = re.fullmatch(rf"(?:(?P<dir>{PORT})\b)?\s*(?P<prefix>.*?)\b(?P<name>{IDENT})(?P<dims>\s*(?:\[[^\]]+\]\s*)*)", field, re.S)
            if not m:
                raise ValueError(f"Unsupported port {field}")
            if m['dir']:
                direction = m['dir']
                shape = re.sub(r"\s+", "", re.sub(r"\b(wire|reg|logic|var|unsigned)\b", "", m['prefix']))
            elif m['prefix'].strip() or not direction:
                raise ValueError(f"Missing port direction in {field}")
            ports[m['name']] = (direction, shape, re.sub(r"\s+", "", m['dims']))
    if fields and re.match(rf"{PORT}\b", fields[0]):
        add(fields)
    else:
        body_no_fn = re.sub(r"\bfunction\b.*?\bendfunction\b", " ", body, flags=re.S)
        # Strip Verilog escaped identifiers (e.g. `\_277_$func$input.v:326$2.b`) so
        # embedded keywords like `input`/`output` inside generated names are ignored.
        body_no_fn = re.sub(r"\\\S+", " ", body_no_fn)
        for decl in re.finditer(rf"(?:(?<=^)|(?<=[;\s])){PORT}\b[^;]*;", body_no_fn):
            # Only the top module interface can supply these names.
            declarations.append(decl.group())
            add(split_fields(decl.group()[:-1]))
        if set(fields) != set(ports):
            raise ValueError("Could not resolve non-ANSI port declarations")
        ports = {name: ports[name] for name in fields}
    if not ports:
        raise ValueError("Empty port list")
    return Interface(header, "\n".join(declarations), ports, params)


def describe_signature_diff(expected: Interface, actual: Interface) -> str:
    """Return concise human/LLM-readable details when module interfaces differ."""
    diffs = []
    if expected.parameters != actual.parameters:
        exp_p, act_p = expected.parameters, actual.parameters
        missing_p = [k for k in exp_p if k not in act_p]
        extra_p = [k for k in act_p if k not in exp_p]
        if missing_p:
            diffs.append(f"missing parameters {missing_p}")
        if extra_p:
            diffs.append(f"unexpected parameters {extra_p}")
        for k in exp_p:
            if k in act_p and exp_p[k] != act_p[k]:
                diffs.append(f"parameter '{k}': expected {exp_p[k]}, got {act_p[k]}")
        if not diffs and list(exp_p) != list(act_p):
            diffs.append("parameter order changed")

    exp_ports, act_ports = expected.ports, actual.ports
    missing = [k for k in exp_ports if k not in act_ports]
    extra = [k for k in act_ports if k not in exp_ports]
    if missing:
        diffs.append(f"missing ports {missing}")
    if extra:
        diffs.append(f"unexpected ports {extra}")
    for k in exp_ports:
        if k in act_ports and exp_ports[k] != act_ports[k]:
            ed, es, edims = exp_ports[k]
            ad, as_, adims = act_ports[k]
            diffs.append(
                f"port '{k}': expected ({ed} {es}{edims}), got ({ad} {as_}{adims})".strip()
            )
    if not (missing or extra) and [k for k in exp_ports] != [k for k in act_ports]:
        diffs.append("port order changed")
    return "; ".join(diffs)


def apply_search_replace_patch(base_source: str, patch_text: str) -> str:
    """Apply localized <<<<<<< SEARCH / ======= / >>>>>>> REPLACE blocks to base RTL."""
    blocks = re.findall(
        r"<<<<<<<\s*SEARCH[ \t]*\r?\n(.*?)\r?\n=======[ \t]*\r?\n(.*?)\r?\n>>>>>>>\s*REPLACE",
        patch_text,
        re.S,
    )
    if not blocks:
        raise ValueError("Patch did not contain valid SEARCH/REPLACE blocks")
    updated = base_source
    for idx, (search, replace) in enumerate(blocks, start=1):
        count = updated.count(search)
        if count == 0:
            # Try line-trimmed normalized match while preserving exact target replacement
            search_norm = "\n".join(line.rstrip() for line in search.splitlines())
            lines = updated.splitlines()
            norm_lines = [line.rstrip() for line in lines]
            s_lines = search_norm.splitlines()
            hits = [
                i for i in range(len(lines) - len(s_lines) + 1)
                if norm_lines[i:i + len(s_lines)] == s_lines
            ]
            if len(hits) != 1:
                raise ValueError(f"Patch hunk #{idx} SEARCH block not uniquely matched in base RTL")
            pos = hits[0]
            updated = "\n".join(lines[:pos] + replace.splitlines() + lines[pos + len(s_lines):]) + "\n"
        elif count > 1:
            raise ValueError(f"Patch hunk #{idx} SEARCH block matched {count} times; provide more context")
        else:
            updated = updated.replace(search, replace, 1)
    if not re.search(r"\bmodule\s+", updated) or not re.search(r"\bendmodule\s*$", uncomment(updated)):
        raise ValueError("Patched RTL lost valid module ... endmodule structure")
    return updated if updated.endswith("\n") else updated + "\n"


def line_snippet(source_text: str, line_no: int) -> str:
    """Return a single concise line snippet for compiler/synthesis error localization."""
    lines = source_text.splitlines()
    if 1 <= line_no <= len(lines):
        return f"Line {line_no}: {lines[line_no - 1].strip()[:140]}"
    return ""


def quick_syntax_check(code: str, top: str, work_dir) -> str | None:
    """Run ~50ms iverilog syntax/elaboration check; return formatted error with line snippet or None."""
    iverilog = shutil.which(os.environ.get("IVERILOG_BIN", "iverilog"))
    if not iverilog:
        return None
    work = Path(work_dir)
    work.mkdir(parents=True, exist_ok=True)
    probe = work / "_syntax_probe.v"
    probe.write_text(code, encoding="utf-8")
    try:
        proc = subprocess.run(
            [iverilog, "-g2012", "-t", "null", "-s", top, probe.name],
            cwd=work,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=5,
        )
        if proc.returncode == 0:
            return None
        raw = (proc.stderr or proc.stdout).strip()
        m = re.search(rf"{re.escape(probe.name)}:(\d+):\s*(.+)", raw)
        if m:
            lineno = int(m.group(1))
            snippet = line_snippet(code, lineno)
            detail = f"{m.group(2).strip()} ({snippet})" if snippet else m.group(2).strip()
            return f"Verilog compile error at {detail}"[:320]
        return f"Verilog compile error: {raw[:260]}"
    except (OSError, subprocess.TimeoutExpired):
        return None
    finally:
        probe.unlink(missing_ok=True)


def extract_verilog(text):
    blocks = re.findall(r"\x60\x60\x60(?:verilog|systemverilog|sv)?[ \t]*\r?\n(.*?)\x60\x60\x60", text, re.S | re.I)
    if len(blocks) > 1:
        raise ValueError("Expected a single complete Verilog block")
    code = (blocks[0] if blocks else text).strip()
    if not re.search(r"\bmodule\s+", code) or not re.search(r"\bendmodule\s*$", uncomment(code)):
        raise ValueError("Model did not return a complete Verilog module")
    return code + "\n"
