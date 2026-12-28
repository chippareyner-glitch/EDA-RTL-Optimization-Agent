"""Evaluate alternative majority equations in the neighborhood of the late local sum."""

from itertools import product
from random import Random
from overlap7 import build as prefix

CASE = 7
HYPOTHESIS = "局部第 5 位采用或传播后，联调其相邻位的多数函数与最高进位，减少跨块重复的门。"
GUARD = "多数函数的所有形式在二值输入下等价。组传播仍使用逐位异或，不能混用逐位或。"
WIN = "对同一位宽重复出现的算术块，先固定有收益的迟到位，再用逐位等价式收敛。"
MISS = "相邻位的逻辑改写没有进一步改善局部第 5 位的收益，保留较早方案。"


def build(forms, group):
    s = prefix(4, 64, 110, 32, 3, group)
    a = s.index("                    localparam [7:0] USE_G")
    b = s.index("                end\n            end", a)
    old = s[a:b]
    expr = [
        "p[i] ? carry[i] : x[i]",
        "g[i] | (p[i] & carry[i])",
        "g[i] | ((x[i] | y[i]) & carry[i])",
        "(x[i] | y[i]) & (g[i] | carry[i])",
        "(x[i] | y[i]) & (~p[i] | carry[i])",
        "p[i] ? carry[i] : y[i]",
    ]
    new = ""
    for k in sorted(set(forms)):
        mask = sum(1 << i for i, v in enumerate(forms) if v == k)
        new += f"                    localparam [7:0] KIND{k} = 8'h{mask:02x};\n"
    for k in sorted(set(forms)):
        new += f"                    if (KIND{k}[i]) assign carry[i+1] = {expr[k]};\n"
    return s.replace(old, new)


def generate():
    for a, b, c, d in product([0, 1], range(6), range(6), range(2)):
        p = [[0, 1, 1, a, b, c, 0, d], 0]
        yield p, build(*p)
    r = Random(1277)
    for _ in range(121):
        f = [0, 1, 1, 1, 0, 2, 0, 0]
        for i in r.sample([1, 2, 3, 4, 5, 7], r.randrange(1, 5)):
            f[i] = r.randrange(6)
        p = [f, r.choice([0, 0, 0, 0, 1, 2, 3])]
        yield p, build(*p)
