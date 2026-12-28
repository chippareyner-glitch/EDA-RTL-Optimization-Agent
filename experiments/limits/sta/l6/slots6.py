"""Decode the three useful read boundaries directly, with per-slot write holds."""

from polar6 import build as polar

CASE = 6


def build(zero, ctrl, mid, flag, flip, hold, enable, reset, gate, tail, full, extra):
    s = polar(zero, ctrl, mid, flag, flip, hold, enable, reset, 1, gate)
    a = s.index("    wire [3:0] select_slot")
    s = s[:a] + s[s.index(";\n", a) + 2 :]
    s = s.replace("state ^ 3'd0;", "state;")
    if tail:
        s = s.replace(
            "EN & ~FULL;",
            ["", "EN & ~full_now;", "EN & (~FULL | EMPTY);", "EN & levels[2] & ~FULL;"][tail],
        )
    if full:
        s = s.replace("full_now = FULL & levels[1]", f"full_now = FULL & levels[{full-1}]")
    if extra & 1:
        s = s.replace("levels[1] & (~RW | FULL);", "(~RW & levels[1]) | full_now;")
    if extra & 2:
        s = s.replace("~(EN & (Rst | EMPTY))", "~EN | (levels[0] & ~Rst)")
    if extra & 4:
        s = s.replace("    wire pop = RW & ~EMPTY;\n", "").replace(
            "Rst | pop", "Rst | (RW & levels[0])"
        )
    if extra & 8:
        s = s.replace("EN & ~Rst & EMPTY", "(EN & EMPTY) & ~Rst")
    return s


def generate():
    from nearby import neighbors

    center = (5, 0, 2, 3, 0, 0, 0, 2, 0, 0, 0, 0)
    yield center, build(*center)
    for k in neighbors(
        center,
        (
            range(4, 7),
            range(4),
            range(3),
            range(4),
            [0, 2, 4, 6],
            range(16),
            range(16),
            range(3),
            range(4),
            range(4),
            range(1, 4),
            range(16),
        ),
        465,
        698,
    ):
        yield k, build(*k)
