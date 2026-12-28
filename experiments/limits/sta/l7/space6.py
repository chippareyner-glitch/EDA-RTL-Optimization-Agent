"""Store free space flags to make the complemented enables available at the FF output."""

from random import Random
from unused6 import build as unused

CASE = 6


def build(inv, polar, mode, guard, hold, keep, code, flip, reset):
    s = unused(polar, guard, hold, mode, keep, reset, code, flip)
    if inv & 8:
        s = s.replace("output reg FULL", "output FULL")
        s = s.replace(
            "    reg [2:0] state;",
            """    reg space;
    assign FULL = ~space;
    reg [2:0] state;""",
        )
        s = s.replace("!Rst) FULL <= next_full;", "!Rst) space <= ~next_full;")
        s = s.replace("w3 = EN & ~FULL;", "w3 = EN & space;")
    if inv & 7:
        s = s.replace("levels = state;", f"levels = state ^ 3'd{inv&7};")
        s = s.replace(
            "state <= {3{~Rst}} & {hi,middle,lo};",
            "state <= ({3{~Rst}} & {hi,middle,lo}) ^ 3'd" + str(inv & 7) + ";",
        )
        for i in (1, 2):
            if inv >> i & 1:
                s = s.replace(f"w{i} = EN & ~levels[{i}];", f"w{i} = EN & state[{i}];")
    return s


def generate():
    for inv in range(16):
        for polar in range(1, 8):
            for keep in (0, 63):
                k = (inv, polar, 0, 0, 0, keep, 0, 0, 0)
                yield k, build(*k)
    r = Random(764)
    for _ in range(380):
        k = tuple(
            r.choice(p)
            for p in (
                [8, 10, 12, 14, 14, 15, r.randrange(16)],
                [3, 5, 6, 7, 7, 7],
                range(4),
                [0, 0, 0, 3, 7, r.randrange(8)],
                [0, 0, 0, 3, 7, r.randrange(8)],
                [0, 0, 7, 56, 63, 63, r.randrange(64)],
                range(4),
                range(8),
                [0, 0, 0, 0, 7],
            )
        )
        yield k, build(*k)
