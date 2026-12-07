"""Launch Yosys with a saved script, bounded wall time and reproducible logs."""

import os
from pathlib import Path
import re
import shutil
import subprocess

from src.config import WORKSPACE_ROOT


def check_top(top):
    if not re.fullmatch(r"[a-zA-Z_][a-zA-Z0-9_$]*", top):
        raise ValueError(f"Unsupported top module name: {top!r}")
    return top


def yosys_path(path):
    value = Path(path).resolve().as_posix()
    if any(char in value for char in '\"\r\n'):
        raise ValueError(f"Unsupported Yosys filename: {value!r}")
    return '"' + value + '"'


def find_yosys(yosys_bin=None):
    configured = yosys_bin or os.environ.get("YOSYS_BIN")
    if configured:
        return shutil.which(str(configured)) or str(configured)
    for name in ("yosys", "yowasp-yosys"):
        if found := shutil.which(name):
            return found
    local = WORKSPACE_ROOT / ".yosys-venv" / "Scripts" / "yowasp-yosys.exe"
    if local.is_file():
        return str(local)
    raise RuntimeError("Install yosys with ABC or set YOSYS_BIN to its executable.")


def run_yosys(script, work_dir, *, name="run", timeout=120, yosys_bin=None):
    work = Path(work_dir).resolve()
    work.mkdir(parents=True, exist_ok=True)
    script_file = work / f"{name}.ys"
    log_file = work / f"{name}.log"
    script_file.write_text(script, encoding="utf-8")
    binary = find_yosys(yosys_bin)
    env = os.environ.copy()
    if Path(binary).stem == "yowasp-yosys":
        env.setdefault("YOWASP_CACHE_DIR", str(WORKSPACE_ROOT / ".yosys-venv" / "cache"))
    log_file.unlink(missing_ok=True)
    try:
        result = subprocess.run([binary, "-Q", "-q", "-l", log_file.name, "-s", script_file.name],
                                cwd=work, env=env, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, timeout=timeout)
    except (subprocess.TimeoutExpired, OSError) as error:
        raise RuntimeError(f"Yosys {name} failed ({error}); see {log_file}") from error
    console = result.stdout.decode("utf-8", errors="replace")
    if not log_file.exists():
        log_file.write_text(console, encoding="utf-8")
    output = log_file.read_text(encoding="utf-8", errors="replace")
    if result.returncode:
        lines = (output + "\n" + console).splitlines()
        error_lines = [line.strip() for line in lines if "ERROR:" in line or "syntax error" in line.lower()]
        detail = error_lines[-1] if error_lines else next((line.strip() for line in reversed(lines) if line.strip()), "")
        m = re.search(r"([^\s:]+\.v):(\d+):", detail)
        if m:
            src_candidate = work / Path(m.group(1)).name
            if not src_candidate.is_file() and (work.parent / "candidate.v").is_file():
                src_candidate = work.parent / "candidate.v"
            if src_candidate.is_file():
                src_lines = src_candidate.read_text(encoding="utf-8", errors="replace").splitlines()
                lineno = int(m.group(2))
                if 1 <= lineno <= len(src_lines):
                    detail = f"{detail} -> `{src_lines[lineno - 1].strip()[:120]}`"
        raise RuntimeError(f"Yosys {name} failed: {detail[:500]} (log: {log_file})")
    return output
