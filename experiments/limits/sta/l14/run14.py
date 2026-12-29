"""Measure each experiment under the pinned protocol, then record its lesson immediately."""

import argparse
import sys
from pathlib import Path

STA = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(STA / "l13"))
import run13
from run13 import run6

OUT = run13.OUT.parent / "l14"
FAMILIES = (
    "splitneg8",
    "twin4",
    "finish7",
    "invertbank5",
    "quiesce7",
    "trimgen5",
    "discard6",
    "holddiv8",
    "onecold6",
    "reject2",
    "seedskip3",
    "diagonal1",
    "zeroprop8",
    "jointtap5",
    "residual8",
    "closepair7",
    "killpair8",
    "fences2",
    "midshare8",
    "stair2",
    "neighbor2",
    "fork8",
    "refit2",
    "phasepin7",
    "toponly8",
    "repack8",
    "stategate5",
    "pairphase8",
    "lighttap5",
    "reusego5",
    "lastxor8",
    "prune2",
    "strictgate4",
    "clearhold6",
)


def parent(i):
    return (STA / "l13_best" / f"case{i}.v").read_text()


if __name__ == "__main__":
    from log14 import record
    from smoke14 import run as check_stimuli

    p = argparse.ArgumentParser()
    p.add_argument("modules", nargs="+", choices=(*FAMILIES, "all"))
    p.add_argument("--jobs", type=int, default=10)
    p.add_argument("--lint-only", action="store_true")
    args = p.parse_args()
    run6.explore3.OUT = OUT
    for name in FAMILIES if "all" in args.modules else args.modules:
        run6.preflight(name, folder=STA / "l14")
        if not args.lint_only:
            check_stimuli([name], min(4, args.jobs))
            run6.explore3.screen(name, args.jobs)
            record(OUT, name)
