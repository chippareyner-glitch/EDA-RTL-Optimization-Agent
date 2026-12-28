"""Measure each experiment under the pinned protocol, then record its lesson immediately."""

import argparse
import sys
from pathlib import Path

STA = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(STA / "l9"))
import run9
from run9 import run6

OUT = run9.OUT.parent / "l10"
FAMILIES = (
    "tiers3",
    "bias4",
    "pairs2",
    "tap3",
    "zeroport6",
    "factor2",
    "carryguard5",
    "isolate8",
    "launch8",
    "dualrail6",
    "shared1",
    "early7",
    "select7",
    "parity5",
    "bound8",
    "reduce8",
    "tailbound8",
    "endpair6",
    "column1",
    "bitwrite8",
    "lane4",
)


def parent(i):
    return (STA / "l9_best" / f"case{i}.v").read_text()


if __name__ == "__main__":
    from log10 import record

    p = argparse.ArgumentParser()
    p.add_argument("modules", nargs="+", choices=(*FAMILIES, "all"))
    p.add_argument("--jobs", type=int, default=10)
    p.add_argument("--lint-only", action="store_true")
    args = p.parse_args()
    run6.explore3.OUT = OUT
    for name in FAMILIES if "all" in args.modules else args.modules:
        run6.preflight(name, folder=STA / "l10")
        if not args.lint_only:
            run6.explore3.screen(name, args.jobs)
            record(OUT, name)
