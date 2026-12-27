"""Derive mixed minterms from a shared endpoint decode to avoid repeated inversions."""

from random import Random
from rails1 import build as rails

CASE = 1


def build(order, left, right, hi, mode, hold, inv, center):
    s = rails(order, 0, center, hi, hold, mode, 0, 0)
    a = s.index("\n", s.index("] z;")) + 1
    b = s.index("\n", s.index("wire d3 =")) + 1
    dec = ""
    for i, form in [(0, 0), (3, 0), (1, left), (2, right)]:
        k = "(* keep *) " if hold >> (5 if i in (0, 3) else 6) & 1 else ""
        x, y = ("ctrl[0]", "ctrl[1]") if i == 1 else ("ctrl[1]", "ctrl[0]")
        eq = ["~ctrl[0] & ~ctrl[1]", "ctrl[0] & ~ctrl[1]", "~ctrl[0] & ctrl[1]", "ctrl[0] & ctrl[1]"][
            i
        ]
        if form:
            eq = ["", f"~(d0 | {y})", f"{x} & ~d3", f"{x} & ~{y}", f"~(d0 | d3 | {y})"][form]
        if inv >> i & 1:
            dec += f"    {k}wire n{i} = ~({eq});\n    wire d{i} = ~n{i};\n"
        else:
            dec += f"    {k}wire d{i} = {eq};\n"
    return s[:a] + dec + s[b:]


def generate():
    r = Random(509)
    for _ in range(555):
        k = (
            r.choice([(1, 2, 0, 3), (0, 3, 1, 2), (2, 1, 3, 0), (3, 0, 2, 1)]),
            r.choice([1, 1, 2, 3]),
            r.choice([1, 1, 2, 3, 4]),
            r.randrange(3),
            r.choice([0, 0, 1, 2, 2]),
            r.randrange(128),
            r.choice([0, 0, 6, 9, 15]),
            r.choice([0, 0, 0, 1, 1, 3, 4]),
        )
        yield k, build(*k)
