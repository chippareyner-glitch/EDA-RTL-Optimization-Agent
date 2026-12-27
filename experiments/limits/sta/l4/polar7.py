"""Use different carry groups at the LSB and MSB ends. Vary the stored sum polarity."""

import re
from random import Random
from segments7 import build as parts

CASE = 7


def build(sizes, w, skip, stride, tail, inv, keep):
    s = parts(sizes, w, skip, stride)
    if tail != w:
        a = s.index("        begin : chunk1")
        t = parts(sizes, tail, skip, stride)
        s = s[:a] + t[t.index("        begin : chunk1") :]
    if not keep & 1:
        s = s.replace("(* keep *) wire gg", "wire gg")
    if not keep & 2:
        s = s.replace("(* keep *) wire pg", "wire pg")
    s = re.sub(r"reg (\[\d+:0\]) r2, r3;", r"reg \1 r2;\n            reg \1 r3;", s)
    for i, name in enumerate(["r1", "r2", "r3"]):
        if not (inv >> i) & 1:
            continue
        # Keep the combinational logic in positive polarity.
        s = re.sub(rf"\b{name} <= (.*?);", rf"{name}_n <= ~(\1);", s)
        s = re.sub(
            r"reg (\[\d+:0\]) " + name + r";",
            rf"reg \1 {name}_n;\n            wire \1 {name} = ~{name}_n;",
            s,
        )
    return s


def generate():
    rng = Random(707)
    for _ in range(210):
        sizes = rng.choice(
            [
                [22, 14, 14, 14],
                [19, 15, 15, 15],
                [20, 16, 14, 14],
                [21, 15, 14, 14],
                [25, 19, 20],
                [24, 20, 20],
                [26, 20, 18],
                [23, 21, 20],
                [21, 21, 22],
                [22, 22, 20],
                [28, 18, 18],
            ]
        )
        k = (
            sizes,
            rng.choice([3, 4, 4, 5]),
            rng.choice([0, 1, 1, 2]),
            rng.choice([4, 5, 6]),
            rng.choice([3, 4, 4, 5]),
            rng.randrange(8),
            rng.choice([1, 2, 3, 3]),
        )
        yield k, build(*k)
