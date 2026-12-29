"""Source rewrites for shared arithmetic and private, cyclic storage."""

import re

from src.utils.verilog_helper import IDENT, interface, uncomment


def factor_sum_pairs(source, top):
    """Regroup flat unsigned sums to reuse already required pairs across branches."""
    code = uncomment(source)
    module = re.search(rf"\bmodule\s+{re.escape(top)}\b.*?\bendmodule\b", code, re.S)
    if not module or "+" not in module[0] or re.search(r"\bsigned\b", module[0]):
        return code
    inputs = {
        n: shape for n, (d, shape, dims) in interface(code, top).ports.items() if d == "input" and not dims
    }
    flat = re.compile(rf"(?<![<>=!])=\s*({IDENT}(?:\s*\+\s*{IDENT})+)\s*;")
    expressions = [(m, re.split(r"\s*\+\s*", m[1])) for m in flat.finditer(module[0])]
    pairs = sorted({tuple(sorted(terms)) for _, terms in expressions if len(terms) == 2})
    if not pairs:
        return code
    body = module[0]
    for match, terms in reversed(expressions):
        if len(terms) < 3 or not set(terms) <= inputs.keys() or len({inputs[t] for t in terms}) != 1:
            continue
        parts = []
        for a, b in pairs:
            if a != b and a in terms and b in terms:
                parts.append(f"({a} + {b})")
                terms.remove(a)
                terms.remove(b)
        if parts:
            body = body[: match.start(1)] + " + ".join(parts + sorted(terms)) + body[match.end(1) :]
    return code[: module.start()] + body + code[module.end() :]


def fold_cyclic_banks(source, top, *, precompute=False):
    """Fold identical phases over disjoint memories with a full broadcast before use.

    Restrict to a single numeric case cycle and full-range ascending loops. The
    state and all arrays must be private. A phase may stall on its initial write.
    Final sequential equivalence is still required.
    """
    code = uncomment(source)
    mod = re.search(rf"\bmodule\s+{re.escape(top)}\b.*?\bendmodule\b", code, re.S)
    if not mod or "for" not in mod[0]:
        return code
    body = mod[0]
    banks = list(re.finditer(rf"\breg\s*(\[[^]]+\])\s*({IDENT})\s*\[([^]:]+):\s*0\s*\]\s*;", body))
    if len(banks) < 2 or len({(m[1], m[3]) for m in banks}) != 1:
        return code
    case = re.search(rf"\bcase\s*\(\s*({IDENT})\s*\)(.*?)\bendcase\b", body, re.S)
    if not case or re.search(r"\b(?:case|default)\b", case[2]):
        return code
    state = re.escape(case[1])
    decl = re.search(rf"\breg\s*\[\d+\s*:\s*0\]\s*{state}\s*;", body)
    if not decl:
        return code
    outside = body[: case.start()] + body[case.end() :]
    outside = re.sub(rf"\b{state}\s*<=\s*0\s*;", "", outside.replace(decl[0], ""))
    if re.search(rf"\b{state}\b", outside):
        return code
    for bank in banks:
        if re.search(rf"\b{re.escape(bank[2])}\b", outside.replace(bank[0], "")):
            return code

    arms = re.split(r"\b(\d+)\s*:\s*(?=begin\b)", case[2])
    if arms[0].strip() or len(arms[1::2]) % len(banks):
        return code
    count = len(arms[1::2])
    period = count // len(banks)
    if period < 2:
        return code
    limit = re.sub(r"\s+", "", banks[0][3])
    if limit.isdecimal():
        bound = str(int(limit) + 1)
    elif re.fullmatch(rf"{IDENT}-1", limit):
        bound = limit[:-2]
    else:
        return code
    phase = []
    for i, (label, text) in enumerate(zip(arms[1::2], arms[2::2])):
        if int(label) != i or not text.strip().endswith("end"):
            return code
        bank = re.escape(banks[i // period][2])
        if i % period == 0:
            # The first access must be an unconditional overwrite inside the loop.
            broadcast = re.search(
                rf"\bfor\s*\(\s*({IDENT})\s*=\s*0\s*;\s*\1\s*<\s*{re.escape(bound)}\s*;"
                rf"\s*\1\s*=\s*\1\s*\+\s*1\s*\)\s*begin\s*{bank}\s*\[\s*\1\s*\]\s*"
                rf"<=\s*{IDENT}\s*;\s*end\s*{state}\s*<=",
                text,
            )
            if not broadcast or len(re.findall(rf"\b{bank}\b", text)) != 1:
                return code
        if len(re.findall(rf"\b{state}\b", text)) != 1:
            return code
        text, changes = re.subn(
            rf"\b{state}\s*<=\s*{(i+1) % count}\s*;", f"{case[1]} <= {(i+1) % period};", text
        )
        if changes != 1:
            return code
        text = re.sub(rf"\b{bank}\b", banks[0][2], text)
        if i < period:
            phase.append(text)
        elif text.split() != phase[i % period].split():
            return code
    if precompute:
        # Move a uniform constant update into the initial write. Keep the
        # intermediate control cycle so ready/busy and read latency are unchanged.
        bank = re.escape(banks[0][2])
        if period < 3 or len(re.findall(rf"\b{bank}\b", phase[0])) != 1:
            return code
        update = re.fullmatch(
            rf"\s*begin\s*for\s*\(\s*({IDENT})\s*=\s*0\s*;\s*\1\s*<\s*{re.escape(bound)}\s*;"
            rf"\s*\1\s*=\s*\1\s*\+\s*1\s*\)\s*begin\s*{bank}\s*\[\s*\1\s*\]\s*"
            rf"<=\s*{bank}\s*\[\s*\1\s*\]\s*([+\-^&|])\s*(\d+)\s*;\s*end\s*"
            rf"({state}\s*<=\s*2\s*;)\s*end\s*",
            phase[1],
        )
        if not update:
            return code
        phase[0], changed = re.subn(
            rf"(\b{bank}\s*\[\s*{IDENT}\s*\]\s*<=\s*{IDENT})\s*;",
            lambda m: f"{m[1]} {update[2]} {update[3]};",
            phase[0],
        )
        if changed != 1:
            return code
        phase[1] = f"begin {update[4]} end"
    new_case = "\n".join(f"    {i}: {arm.strip()}" for i, arm in enumerate(phase))
    body = body[: case.start(2)] + "\n" + new_case + "\n" + body[case.end(2) :]
    for bank in banks[1:]:
        body = body.replace(bank[0], "", 1)
        if re.search(rf"\b{re.escape(bank[2])}\b", body):
            return code
    body = body.replace(decl[0], f"reg [{(period-1).bit_length()-1}:0] {case[1]};", 1)
    return code[: mod.start()] + body + code[mod.end() :]


def fold_and_precompute(source, top):
    return fold_cyclic_banks(source, top, precompute=True)
