"""Revisit the three local carry steps after both boundaries have changed."""

from itertools import product
from random import Random
from twin7 import GUARD, build as local

CASE = 7
HYPOTHESIS = "局部前缀统一换用或传播时第 6 位和缩短，尝试改变其内部三位的多数式、组输出和前级逻辑。"
WIN = "局部前缀内部沿用或传播，在组的前级和后级逐位复测多数式。"
MISS = "局部三位统一使用或传播已经足够，混合表达未获进一步净收益。"


def build(kinds, carry, forms):
    s = local(forms, 2)
    opts = [
        "p[L+t] ? c[t] : x[L+t]",
        "g[L+t] | (p[L+t] & c[t])",
        "g[L+t] | ((x[L+t] | y[L+t]) & c[t])",
        "(x[L+t] | y[L+t]) & (g[L+t] | c[t])",
        "(x[L+t] | y[L+t]) & (~p[L+t] | c[t])",
    ]
    lines = [f"if (t == {i}) assign c[t+1] = {opts[v]};" for i, v in enumerate(kinds)]
    s = s.replace("assign c[t+1] = " + opts[2] + ";", "\n                        ".join(lines))
    if carry:
        s = s.replace("pg ? carry[L] : gg", "gg | (pg & carry[L])")
    return s


def generate():
    for a, b, c in product(range(5), range(5), range(2)):
        p = [[2, a, b], c, [0, 1, 4, 1, 0, 2, 0, 4]]
        yield p, build(*p)
    for a, b, c, d in product([1, 2, 4], [1, 2, 4], [0, 1, 2, 4], [0, 1, 2, 4]):
        p = [[2, 2, 2], 0, [0, a, 4, b, c, 2, 0, d]]
        yield p, build(*p)
    r = Random(12721)
    for _ in range(62):
        p = [
            [r.randrange(5) for i in range(3)],
            r.randrange(2),
            [0, r.choice([1, 4]), 4, 1, r.choice([0, 1]), 2, 0, 4],
        ]
        yield p, build(*p)
