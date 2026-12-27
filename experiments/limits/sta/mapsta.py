"""Map plain RTL to Nangate45 and time the flattened design with native Yosys STA."""

from libspec import model
from config_local import WORK, HERE as HERE, TOP, GOLD, LIB
from pathlib import Path
import re, subprocess, os
from concurrent.futures import ThreadPoolExecutor

ROOT = WORK / "alignment"
BIN = os.environ.get("STA_YOSYS", "yosys")
FLOWS = {
    "synth": "synth -flatten -top @TOP@ -noabc",
    "manual": "proc; flatten; opt; memory_map; opt; techmap; opt",
    "generic": "synth -flatten -top @TOP@",
}
SHOT = [
    None,
    (39.4, 275),
    (89.4, 1023),
    (429.9, 1955),
    (759.2, 4650),
    (157.7, 787),
    (228.6, 551),
    (2440.9, 1263),
    (408.4, 981),
]


def invoke(binary, script, w):
    cmd = subprocess.run(
        [binary, "-QT", "-p", script], cwd=w, capture_output=True, text=True, timeout=60
    )
    if cmd.returncode:
        raise RuntimeError(cmd.stdout[-400:] + cmd.stderr[-600:])
    return cmd.stdout


def timinglib(method="33"):
    return "".join(
        v
        for k, v in model(method).items()
        if not k.startswith(("SDFF", "DL", "TINV", "TBUF", "CLKGATE"))
    )


def mapped(i, p, flow, binary=BIN):
    top = TOP[i]
    return f'''read_verilog -sv "{Path(p).resolve()}"; hierarchy -check -top {top}; {FLOWS[flow].replace("@TOP@", top)}; dfflibmap -liberty "{LIB}"; abc -liberty "{LIB}"; clean; delete t:$scopeinfo; stat -liberty "{LIB}" {top}'''


def probe(i, flow, binary, methods):
    w = ROOT / "probe" / f"{flow}{i}"
    w.mkdir(exist_ok=True, parents=True)
    cmd = mapped(i, GOLD / f"case{i}/rtl.v", flow) + "; write_json mapped.json; design -save mapped"
    for k in methods:
        cmd += f'; design -load mapped; read_verilog -specify "{ROOT}/{k}.v"; sta {TOP[i]}'
    log = invoke(binary, cmd, w)
    (w / "log").write_text(log)
    a = float(re.findall(r"Chip area for module .*: ([\d.]+)", log)[-1])
    ts = list(map(int, re.findall(r"Latest arrival time in .*? is (\d+)", log)))
    assert len(ts) == len(methods), (i, flow, ts)
    return a, ts


if __name__ == "__main__":
    methods = ["33", "median", "mean", "23", "32", "34", "43"]
    ROOT.mkdir(exist_ok=True, parents=True)
    for k in methods:
        (ROOT / f"{k}.v").write_text(timinglib(k))
    with ThreadPoolExecutor(8) as pool:
        for ans in pool.map(
            lambda args: probe(*args, BIN, methods), [(i, f) for i in range(1, 9) for f in FLOWS]
        ):
            print(ans, flush=True)


def measure(i, path, flow, binary=BIN, timing=None, outdir=None):
    top = TOP[i]
    lib = timing or (ROOT / "33.v")
    cmd = (
        mapped(i, path, flow)
        + f'; read_verilog -specify "{lib.resolve()}"; check -assert {top}; sta {top}'
    )
    if outdir:
        outdir.mkdir(parents=True, exist_ok=True)
        cmd += "; write_json mapped.json"
        (outdir / "map.ys").write_text(cmd.replace("; ", "\n") + "\n")
    log = invoke(binary, cmd, outdir)
    if outdir:
        (outdir / "map.log").write_text(log)
    if re.search(
        "has no timing arcs|not recognised|not a black|unknown area|No timing paths", log, re.I
    ):
        raise ValueError([ln for ln in log.splitlines() if "arning" in ln][:10])
    a = float(re.findall(r"Chip area for module .*: ([\d.]+)", log)[-1])
    t = int(re.findall(r"Latest arrival time in .*? is (\d+)", log)[-1])
    return (a, t)
