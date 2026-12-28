"""Explore a fresh set of architectures around the verified L6 files."""

import argparse
import sys
from pathlib import Path

STA = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(STA / "l6"))
import run6

OUT = run6.OUT.parent / "l7"


def parent(i):
    return (STA / "l6_best" / f"case{i}.v").read_text()


FAMILIES = (
    "decoder1",
    "residue2",
    "anticipate3",
    "zero4",
    "raw5",
    "polarity5",
    "taps5",
    "unused6",
    "space6",
    "partial6",
    "six7",
    "parallel7",
    "seven7",
    "octets7",
    "msb8",
)
if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("modules", nargs="+", choices=(*FAMILIES, "all"))
    p.add_argument("--jobs", type=int, default=10)
    p.add_argument("--lint-only", action="store_true")
    args = p.parse_args()
    run6.explore3.OUT = OUT
    for m in FAMILIES if "all" in args.modules else args.modules:
        run6.preflight(m, folder=STA / "l7")
        if not args.lint_only:
            run6.explore3.screen(m, args.jobs)
