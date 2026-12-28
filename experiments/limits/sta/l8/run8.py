"""Evaluate L8 with unchanged elaboration and dual STA flows."""

import argparse
import sys
from pathlib import Path

STA = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(STA / "l7"))
import run7
from run7 import run6

OUT = run7.OUT.parent / "l8"


def parent(i):
    return (STA / "l7_best" / f"case{i}.v").read_text()


FAMILIES = (
    "block7",
    "front5",
    "mixed6",
    "refine7",
    "taporder2",
    "revisit5",
    "combine7",
    "mixcmp3",
    "refcmp3",
)
if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("modules", nargs="+", choices=(*FAMILIES, "all"))
    p.add_argument("--jobs", type=int, default=10)
    p.add_argument("--lint-only", action="store_true")
    args = p.parse_args()
    run6.explore3.OUT = OUT
    for name in FAMILIES if "all" in args.modules else args.modules:
        run6.preflight(name, folder=STA / "l8")
        if not args.lint_only:
            run6.explore3.screen(name, args.jobs)
