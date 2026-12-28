"""Measure each experiment under the pinned protocol, then record its lesson immediately."""

import argparse
import sys
from pathlib import Path

STA = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(STA / "l11"))
import run11
from run11 import run6

OUT = run11.OUT.parent / "l12"
FAMILIES = (
    "signedstep4",
    "railsplit1",
    "taps3",
    "overlap7",
    "cycle8",
    "recover7",
    "share8",
    "first6",
    "idlephase8",
    "shiftphase8",
    "divphase8",
    "highfan5",
    "edge2",
    "tailbit8",
    "major7",
    "feedback8",
    "portneg8",
    "twin7",
    "anchors8",
    "rejoin7",
    "midgate8",
)


def parent(i):
    return (STA / "l11_best" / f"case{i}.v").read_text()


if __name__ == "__main__":
    from log12 import record
    from smoke12 import run as check_stimuli

    p = argparse.ArgumentParser()
    p.add_argument("modules", nargs="+", choices=(*FAMILIES, "all"))
    p.add_argument("--jobs", type=int, default=10)
    p.add_argument("--lint-only", action="store_true")
    args = p.parse_args()
    run6.explore3.OUT = OUT
    for name in FAMILIES if "all" in args.modules else args.modules:
        run6.preflight(name, folder=STA / "l12")
        if not args.lint_only:
            check_stimuli([name], min(4, args.jobs))
            run6.explore3.screen(name, args.jobs)
            record(OUT, name)
