"""Six short local sums with registered or regrouped block propagation."""

from random import Random
from five7 import build as five

CASE = 7


def build(sizes, w, skip, a, b, style, keep, split, alt, register, join):
    s = five(sizes, w, skip, a, b, style, keep, split, alt | 4)
    for i, n in enumerate(sizes[1:-1], 1):
        begin = s.index(f"begin : chunk{i}")
        u = s.index("            (* keep *) wire propagate =", begin)
        v = s.index("            reg cin;", u)
        if register >> (i - 1) & 1:
            defs = "            reg propagate;\n            always @(posedge clk) propagate <= &p;\n"
        else:
            defs = f"            (* keep *) wire propagate = &r1[{n-1}:0];\n"
        last = i - 1
        expr = f"r1[{n}] | (propagate & chunk{last}.cout)"
        if last and join >> (i - 2) & 1:
            defs += f"""            wire pair_g = r1[{n}] | (propagate & chunk{last}.r1[{sizes[last]}]);
            wire pair_p = propagate & chunk{last}.propagate;
"""
            expr = f"pair_g | (pair_p & chunk{i-2}.cout)"
        s = s[:u] + defs + f"            wire cout = {expr};\n" + s[v:]
    return s


def generate():
    r = Random(716)
    for _ in range(260):
        k = tuple(
            r.choice(o)
            for o in (
                [
                    [12, 10, 10, 10, 11, 11],
                    [14, 10, 10, 10, 10, 10],
                    [12, 10, 10, 11, 11, 10],
                    [11, 11, 11, 11, 10, 10],
                    [11, 10, 10, 11, 11, 11],
                    [12, 11, 11, 10, 10, 10],
                    [13, 10, 10, 10, 10, 11],
                ],
                [3, 3, 3, 3, 4],
                [0, 1, 1, 1, 2],
                [4, 5, 5, 6],
                [8, 9, 9, 10],
                [0, 3, 4, 5, 5, 5, 7],
                [2, 3, 3, 3],
                [0, 0, 1],
                [0, 1, 2, 2, 2, 3],
                [0, 0, 0, 1, 1, 2, 3, 7, 15],
                [0, 0, 0, 0, 1, 2, 4, 5, 7],
            )
        )
        yield k, build(*k)
