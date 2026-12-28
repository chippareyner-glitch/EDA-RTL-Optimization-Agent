"""Measure each experiment under the pinned protocol, then record its lesson immediately."""

import argparse
import sys
from pathlib import Path

STA = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(STA / "l8"))
import run8
from run8 import run6

OUT = run8.OUT.parent / "l9"
FAMILIES = (
    "grain3",
    "local7",
    "pick7",
    "skipcmp3",
    "split5",
    "correct7",
    "align3",
    "lanes1",
    "tie2",
    "stage4",
    "refine2",
    "finaltap7",
    "dual2",
)


def parent(i):
    return (STA / "l8_best" / f"case{i}.v").read_text()


if __name__ == "__main__":
    from lessons import record

    p = argparse.ArgumentParser()
    p.add_argument("modules", nargs="+", choices=(*FAMILIES, "all"))
    p.add_argument("--jobs", type=int, default=10)
    p.add_argument("--lint-only", action="store_true")
    args = p.parse_args()
    run6.explore3.OUT = OUT
    for name in FAMILIES if "all" in args.modules else args.modules:
        run6.preflight(name, folder=STA / "l9")
        if not args.lint_only:
            run6.explore3.screen(name, args.jobs)
            record(OUT, name)
