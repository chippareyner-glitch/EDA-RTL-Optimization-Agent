"""Move one or two physical and logical inversions around carry 5 to carry 8."""

from trimgen5 import build as trim, GUARD
from random import Random
from itertools import product

CASE = 5
OBSERVED = "76 份超过上轮，最优仅追平本轮此前最佳。不要重复计分。"
HYPOTHESIS = (
    "在第 8 位反相的前提下，第 7 位异或成为最长路径。联调 5 至 7 位生成项、传播来源与保留极性。"
)
WIN = "上段变化会同时影响第 7 位和末进位，按两条完整路径重新决定保留点。"
MISS = "第 7 位和与最高进位共同受限，单独移动上段取反位置未能继续得分。"


def build(pos, neg, pol, shape, keep):
    s = trim(256 ^ pol, pos, neg, 0, 0)
    if shape & 1:
        s = s.replace("p[7] & (g[7] | g[6])", "g[7] | (p[7] & g[6])")
    if shape & 2:
        s = s.replace("p[7] & (g[7] | g[6])", "raw_p[7] & (g[7] | g[6])")
    if shape & 4:
        s = s.replace("&p[7:6]", "&raw_p[7:6]")
    if shape & 8:
        s = s.replace("g[6] | (raw_p[6] & c[6])", "raw_p[6] & (g[6] | c[6])")
    if shape & 16:
        s = s.replace("g[5] | (p[5] & c[5])", "p[5] & (g[5] | c[5])")
    if shape & 32:
        s = s.replace("co & prev[8]", "co & data_out[8]")
    for i, n in enumerate(("gen8", "pass8", "gen5", "pass5")):
        if keep >> i & 1:
            s = s.replace("(* keep *) wire " + n, "wire " + n)
    return s


def generate():
    for m, n in product(range(8), range(8)):
        if m & n:
            continue
        for a in (0, 1, 2, 4, 8, 16, 32, 6):
            p = [(m << 5) | 30, (n << 5) | 1, 0, a, 0]
            yield p, build(*p)
    r = Random(1455)
    for _ in range(210):
        m = r.choice([30, 94, 158, 222, 158, 158])
        p = [
            m,
            r.choice([33, 1, 32, 33]),
            r.choice([0, 0, 0, 1 << r.choice([2, 3, 4, 5, 6, 7, 9])]),
            r.choice([0, 0, 0, 8, r.randrange(64)]),
            r.choice([0, 1, 2, 3, 4, 8, 12, r.randrange(16)]),
        ]
        yield p, build(*p)
