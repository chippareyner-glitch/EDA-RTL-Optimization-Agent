"""Differential four-state gate before scoring. Reuse the repository's finite stimuli."""

from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import importlib
import json
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

from run14 import FAMILIES
from config_local import GOLD, TOP
from stress import PATTERNS

# Small enough for every candidate. Full proofs of selected RTL are separate.
CYCLES = {1: 2048, 2: 384, 3: 64, 4: 2048, 5: 64, 6: 64, 7: 64, 8: 96}
SEED = 0x5A17BEEF


def harness(i, items):
    top = TOP[i]
    prefix = (GOLD / f"tb/case{i}_tb.v").read_text().split("  initial begin")[0]
    outputs = re.findall(r"^\s*wire\s+(?:\[[^\]]+\]\s+)?(\w+)\s*;", prefix, re.M)
    ports = re.search(rf"\b{top}\s+dut\s*\((.*?)\);", prefix, re.S)
    if not ports or not outputs:
        raise ValueError(f"Unexpected reference testbench for {top}")
    connections = ports[1]
    for port in outputs:
        connections, count = re.subn(rf"\.{port}\s*\(\s*{port}\s*\)", f".{port}()", connections)
        if count != 1:
            raise ValueError(port)

    def values(mod):
        return "{" + ",".join(f"{mod}.{p}" for p in outputs) + "}"

    source = ["`default_nettype none"]
    instances = [prefix]
    checks = []
    for j, (key, design) in enumerate(items):
        name = f"trial{j}"
        source.append(design.replace(f"module {top}", f"module {name}", 1))
        instances.append(f"{name} u{j}({connections});")
        checks.append(
            f'if ({values("dut")} !== {values("u"+str(j))}) $fatal(1,"case{i} {key} step=%0d ref=%h trial=%h",k,{values("dut")},{values("u"+str(j))});'
        )
    _, pattern = PATTERNS[i]
    if i == 8:
        # Cycle 0 resets the state. The divisor remains unknown until a load.
        pattern += "\nif (k==1) opn_valid=0;"
    step = "#3; clk=1; #3; clk=0; #2;" if i >= 5 else "#8;"
    return "\n".join(
        [
            *source,
            *instances,
            "initial begin",
            f"rnd = 32'h{SEED:08x};",
            "clk=0;" if i >= 5 else "",
            f"for (k=0;k<{CYCLES[i]};k=k+1) begin",
            "rnd=rnd*1664525+1013904223;",
            pattern,
            step,
            *checks,
            "end",
            '$display("PASS");',
            "end",
            "endmodule",
        ]
    )


def simulate(batch):
    i, items = batch
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / "probe.sv"
        path.write_text(harness(i, items))
        compiled = subprocess.run(
            ["iverilog", "-g2012", "-s", "tb", "-o", "sim", GOLD / f"case{i}/rtl.v", path],
            cwd=tmp,
            text=True,
            stderr=subprocess.PIPE,
            timeout=90,
        )
        if compiled.returncode:
            raise ValueError(compiled.stderr)
        for line in compiled.stderr.splitlines():
            if "Anachronistic use of named begin" not in line:
                print(line)
        output = subprocess.run(["vvp", "sim"], cwd=tmp, timeout=90, text=True, capture_output=True)
        if output.returncode:
            raise ValueError(output.stdout + output.stderr)
        output = output.stdout
        if output.strip() != "PASS":
            raise ValueError(output)


def run(modules, jobs):
    seen = {}
    for name in modules:
        gen = importlib.import_module(name)
        dest = seen.setdefault(gen.CASE, {})
        for _, design in gen.generate():
            dest[sha256(design.encode()).hexdigest()] = design
    results = []
    with ThreadPoolExecutor(jobs) as pool:
        for i, designs in sorted(seen.items()):
            items = sorted(designs.items())
            batch_size = 6 if i == 4 else 24
            batches = [(i, items[n : n + batch_size]) for n in range(0, len(items), batch_size)]
            list(pool.map(simulate, batches))
            report = dict(
                case=i,
                distinct=len(items),
                cycles=CYCLES[i],
                ref_sha256=sha256((GOLD / f"case{i}/rtl.v").read_bytes()).hexdigest(),
                stimuli_sha256=sha256(harness(i, []).encode()).hexdigest(),
                pool_sha256=sha256("".join(sorted(designs)).encode()).hexdigest(),
            )
            results.append(report)
            print(i, len(items), CYCLES[i], "PASS", flush=True)
    return dict(seed=SEED, rows=results)


if __name__ == "__main__":
    import argparse

    p = argparse.ArgumentParser()
    p.add_argument("modules", nargs="+", choices=(*FAMILIES, "all"))
    p.add_argument("--jobs", type=int, default=4)
    p.add_argument("--save", type=Path)
    args = p.parse_args()
    report = run(FAMILIES if "all" in args.modules else args.modules, args.jobs)
    if args.save:
        args.save.write_text(json.dumps(report, indent=2) + "\n")
