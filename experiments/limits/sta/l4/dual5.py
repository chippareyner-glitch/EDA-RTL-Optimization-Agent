"""Alternate equivalent majority forms when generate implies propagate."""

from random import Random
from merge5 import build as merge

CASE = 5


def build(cut, mix, keep, mask, guard, frm, early, side):
    s = merge(cut, 0, mix, 0, keep, frm, guard)
    a = s.index("    genvar i;")
    b = s.index("    wire [7:0] low")
    terms = []
    for i in range(7):
        expr = f"(g[{i}] | c[{i}]) & p[{i}]" if mask >> i & 1 else f"g[{i}] | (p[{i}] & c[{i}])"
        if side and i == cut - 1:
            expr = f"g[{i}] | ((data_in[{i}] | data_out[{i}]) & c[{i}])"
        terms.append(f"    assign c[{i+1}] = {expr};")
    s = s[:a] + "\n".join(terms) + "\n" + s[b:]
    if early & 1:
        s = s.replace("co & prev[8]", "co & data_out[8]")
    if early & 2:
        s = s.replace("wire more = |phase;", "(* keep *) wire more = |phase;")
    return s


def generate():
    rng = Random(803)
    for _ in range(590):
        k = tuple(
            rng.choice(p)
            for p in (
                [3, 4, 4, 5, 5, 6],
                [0, 1, 2, 3],
                [0, 1, 3, 4, 5, 7, 8, 8, 9, 10, 11, 12, 13, 15],
                [0, 42, 84, 126, 6, 24, 96, 30, 120, rng.randrange(128)],
                range(8),
                [0, 0, 1, 1, 2],
                range(4),
                [0, 0, 1],
            )
        )
        yield k, build(*k)
