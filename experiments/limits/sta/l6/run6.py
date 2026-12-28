"""Screen L6 with the frozen L5 protocol. Check every elaborated design for missing nets."""

import argparse
from hashlib import sha256
import importlib
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

STA = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(STA / "l5"))
from run5 import explore3, ROOT
from config_local import TOP

OUT = ROOT / "l6"
FAMILIES = (
    "align8",
    "bits2",
    "five7",
    "fold6",
    "free6",
    "half5",
    "idle8",
    "mix5",
    "negate8",
    "negative1",
    "occupy6",
    "polar6",
    "ports6",
    "prefix5",
    "product1",
    "reserve6",
    "slots6",
    "sparse6",
    "strict4",
    "taper3",
    "tree2",
    "tune7",
    "adjacent1",
)


def parent(i):
    return (STA / "l5_best" / f"case{i}.v").read_text()


def check_shifts(batch, hashes, path):
    # An unselected product-of-sums clause is true, whereas overflow bits must be zero.
    n = len(hashes)
    batch.append(f"""module exhaustive;
    reg [7:0] data;
    reg [2:0] ctrl;
    wire [7:0] expected = data >> ctrl;
    wire [{8*n-1}:0] outputs;
    integer i;
""")
    for j, h in enumerate(hashes):
        batch.append(f"    test_{h[:16]} u{j}(data,ctrl,outputs[{8*j}+:8]);")
    batch.append(f"""    initial begin
        for (i=0;i<2048;i=i+1) begin
            {{ctrl,data}} = i[10:0];
            #1;
            if (outputs !== {{{n}{{expected}}}}) begin""")
    for j, h in enumerate(hashes):
        batch.append(
            f'            if (outputs[{8*j}+:8] !== expected) $fatal(1, "{h[:16]} ctrl=%d data=%h",ctrl,data);'
        )
    batch.append("        end end end endmodule")
    path.write_text("\n".join(batch))
    executable = path.with_suffix(".vvp")
    subprocess.run(["iverilog", "-g2012", "-s", "exhaustive", "-o", executable, path], check=True)
    subprocess.run(["vvp", executable], check=True)


def preflight(name, folder=STA / "l6"):
    gen = importlib.import_module(name)
    if Path(gen.__file__).parent != folder:
        raise ValueError(f"Conflicting module name {name}")
    designs = {sha256(s.encode()).hexdigest(): s for _, s in gen.generate()}
    top = "module " + TOP[gen.CASE]
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / f"{name}.sv"
        items = list(designs.items())
        for offset in range(0, len(items), 48):
            batch = ["`default_nettype none"]
            for h, s in items[offset : offset + 48]:
                if s.count(top) != 1:
                    raise ValueError(f"Missing or duplicate {top} in {h}")
                batch.append(s.replace(top, f"module test_{h[:16]}", 1))
            if gen.CASE == 1:
                check_shifts(batch, [h for h, _ in items[offset : offset + 48]], path)
                continue
            path.write_text("\n".join(batch))
            run = subprocess.run(
                ["iverilog", "-g2012", "-tnull", path], text=True, stderr=subprocess.PIPE
            )
            for line in run.stderr.splitlines():
                if "Anachronistic use of named begin" not in line:
                    print(line, file=sys.stderr)
            run.check_returncode()
    print(name, len(designs), "exhaustively checked" if gen.CASE == 1 else "elaborated", flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("modules", nargs="+", choices=(*FAMILIES, "all"))
    p.add_argument("--jobs", type=int, default=10)
    p.add_argument("--lint-only", action="store_true")
    args = p.parse_args()
    explore3.OUT = OUT
    for module in FAMILIES if "all" in args.modules else args.modules:
        preflight(module)
        if not args.lint_only:
            explore3.screen(module, args.jobs)
