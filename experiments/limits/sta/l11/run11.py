"""Measure each experiment under the pinned protocol, then record its lesson immediately."""

import argparse
import sys
from pathlib import Path

STA = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(STA / "l10"))
import run10
from run10 import run6

OUT = run10.OUT.parent / "l11"
FAMILIES = (
    "bypass8",
    "joint8",
    "sparsezero3",
    "portqn6",
    "trim8",
    "leaf3",
    "post7",
    "selectbit8",
    "start2",
    "recode3",
    "factorpass5",
)


def parent(i):
    return (STA / "l10_best" / f"case{i}.v").read_text()


if __name__ == "__main__":
    from log11 import record
    from smoke11 import run as check_stimuli

    p = argparse.ArgumentParser()
    p.add_argument("modules", nargs="+", choices=(*FAMILIES, "all"))
    p.add_argument("--jobs", type=int, default=10)
    p.add_argument("--lint-only", action="store_true")
    args = p.parse_args()
    run6.explore3.OUT = OUT
    for name in FAMILIES if "all" in args.modules else args.modules:
        run6.preflight(name, folder=STA / "l11")
        if not args.lint_only:
            check_stimuli([name], min(4, args.jobs))
            run6.explore3.screen(name, args.jobs)
            record(OUT, name)
