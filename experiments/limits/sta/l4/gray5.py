"""Choose idle polarity and prefix boundaries for the masked accumulator."""

from random import Random
from focus5 import build as focus

CASE = 5


def build(cut, mix, keep, guard, frm, early, inv, swap, gray):
    s = focus(cut, mix, keep, guard, frm, early, inv, swap)
    if gray:
        s = s.replace(
            "reg [1:0] phase;", f"reg [1:0] state;\n    wire [1:0] phase = state ^ 2'd{gray};"
        )
        s = s.replace("phase <= 0;", f"state <= 2'd{gray};")
        s = s.replace(
            "phase <= {phase[0], go & ~phase[1]};",
            f"state <= {{phase[0], go & ~phase[1]}} ^ 2'd{gray};",
        )
    return s


def generate():
    r = Random(661)
    for _ in range(515):
        k = tuple(
            r.choice(ls)
            for ls in (
                [4, 5, 5, 5, 6, 6],
                range(4),
                [8, 9, 11, 12, 12, 13, 13],
                range(8),
                [0, 0, 1],
                range(4),
                range(2),
                range(4),
                [1, 2, 3],
            )
        )
        yield k, build(*k)
