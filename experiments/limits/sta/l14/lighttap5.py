"""Filter generate anchors by the late terms under the new state coding."""

from stategate5 import build as state, GUARD
from trimgen5 import build as trim
from random import Random
from itertools import product

CASE = 5
OBSERVED = "拼接算术段时换回了独立的活动位表达式。这组单列，下一组用相同参数复测。"
HYPOTHESIS = "改变状态后，两个流程分别从第 4 与第 2 位开始。逐位检查哪些进位生成项仍需保留，以及第 5 位旁路的生成顺序。"
WIN = "控制位极性也会改变生成项的最佳保留集合，用含负收益的加权分筛选。"
MISS = "两路对第 5 位进位的最佳保留条件不同，保持现有生成次序。"


def build(g, ng, act, minor):
    s = state(3, 0, 1, 2, 0, 158)
    t = trim(256, g, ng, 0, 0)
    a = "    wire [7:0] ng ="
    s = s[: s.index(a)] + t[t.index(a) :]
    val = "g[2]"
    for j in (3, 4):
        q = f"raw_p[{j}]" if not act >> (j - 1) & 1 else f"p[{j}]"
        val = f"({q} & (g[{j}] | {val}))" if act >> (j - 3) & 1 else f"(g[{j}] | ({q} & {val}))"
    a = s.index("wire gen5 = ") + len("wire gen5 = ")
    s = s[:a] + val + s[s.index(";", a) :]
    if minor & 1:
        s = s.replace("g[1] | (raw_p[1] & c[1])", "raw_p[1] & (g[1] | c[1])")
    if minor & 2:
        s = s.replace("raw_p[3] & (g[3] | c[3])", "g[3] | (raw_p[3] & c[3])")
    if minor & 4:
        s = s.replace("g[2] | (raw_p[2] & c[2])", "raw_p[2] & (g[2] | c[2])")
    return s


def generate():
    for n in range(256):
        p = [158 & ~n, 33 & ~n, 3, 0]
        yield p, build(*p)
    for a, b in product(range(16), range(8)):
        p = [158, 33, a, b]
        yield p, build(*p)
    r = Random(14511)
    for _ in range(145):
        m = r.choice([0, 1 << r.randrange(8), r.randrange(256)])
        p = [
            r.choice([158, 222, 94, 30]) ^ m,
            33 & ~m,
            r.choice([3, 3, 3, 3, r.randrange(16)]),
            r.randrange(8),
        ]
        yield p, build(*p)
