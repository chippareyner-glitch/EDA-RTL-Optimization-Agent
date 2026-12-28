"""Use an explicit choice at each write port, while keeping reset-safe carry generation."""

from random import Random
from itertools import product
from trim8 import build as prior, GUARD

CASE = 8
HYPOTHESIS = "目前将第 0、1、5 位用门控异或，其余用选择器。穷举其余四位的不同选择逻辑，再复查相邻位。"
WIN = "合并局部进位旁路和不同写门型，保留经过单独验证的最优实现。"
MISS = "逐位混合其他选择器形式没有新增收益，停止对余数写回的细分。"


def build(forms, orient, top, keep):
    s = prior(35, orient, top, keep, 2, 0)
    for i, e in enumerate(forms):
        if not e:
            continue
        a = s.index(f"assign next_r[{i}] = ")
        a = s.index("=", a) + 2
        b = s.index(";", a)
        d, t, x = f"delta[{i}]", f"sub[{i}]", f"r[{i}]"
        v = [
            "",
            f"({t} | ~CO) & ({x} | CO)",
            f"({t} & CO) | ({x} & ~CO)",
            f"{x} ^ (CO & {d})",
            f"CO ? {t} : {x}",
        ][e]
        s = s[:a] + v + s[b:]
    return s


def generate():
    for c in product(range(3), repeat=4):
        p = ([0, 0, c[0], c[1], c[2], 0, c[3]], 8, 200, 5)
        yield p, build(*p)
    r = Random(1148)
    for _ in range(216):
        opts = [
            r.choice([0, 0, 0, 0, 1, 2, 4] if j in (0, 1, 5) else [0, 0, 0, 1, 2, 3]) for j in range(7)
        ]
        p = (
            opts,
            r.choice([8, 8, 8, 0, 4, 16, 24]),
            r.choice([200, 200, 200, 128, 208, 216, 192]),
            r.choice([5, 5, 5, 5, 1, 13, 7]),
        )
        yield p, build(*p)
