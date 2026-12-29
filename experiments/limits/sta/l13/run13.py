"""Measure each experiment under the pinned protocol, then record its lesson immediately."""

import argparse
import sys
from pathlib import Path

STA = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(STA / "l12"))
import run12
from run12 import run6

OUT = run12.OUT.parent / "l13"
FAMILIES = (
    "flags7",
    "lattice1",
    "orhalf5",
    "gap3",
    "writeback6",
    "ragged2",
    "crossbar8",
    "predict4",
    "cap8",
    "packedphase8",
    "bitphase7",
    "decode6",
    "side8",
    "productlow1",
    "lowctrl8",
    "outgate7",
    "opposite7",
    "outfix7",
    "bankpol7",
    "rempol8",
    "trial8",
    "major3",
    "zerosign2",
)


def parent(i):
    return (STA / "l12_best" / f"case{i}.v").read_text()


if __name__ == "__main__":
    from log13 import record
    from smoke13 import run as check_stimuli

    p = argparse.ArgumentParser()
    p.add_argument("modules", nargs="+", choices=(*FAMILIES, "all"))
    p.add_argument("--jobs", type=int, default=10)
    p.add_argument("--lint-only", action="store_true")
    args = p.parse_args()
    run6.explore3.OUT = OUT
    for name in FAMILIES if "all" in args.modules else args.modules:
        run6.preflight(name, folder=STA / "l13")
        if not args.lint_only:
            check_stimuli([name], min(4, args.jobs))
            run6.explore3.screen(name, args.jobs)
            record(OUT, name)
