"""Apply the late-bit mapping to both critical local carry boundaries."""

from itertools import product
from major7 import GUARD, build as majority

CASE = 7
HYPOTHESIS = "同时固定第 2 位和最高位的或与式，再调整第 1、3、4 位和局部前缀输入。"
WIN = "保留重复命中的边界表达，再在相邻位做小范围穷举。"
MISS = "在第 2 位和最高位同时使用或与式后，继续改动周边进位没有额外收益。"


def build(forms, kind):
    s = majority(forms, 0)
    alt = [
        "p[L+t] ? c[t] : y[L+t]",
        "p[L+t] ? c[t] : x[L+t]",
        "g[L+t] | ((x[L+t] | y[L+t]) & c[t])",
        "(x[L+t] | y[L+t]) & (c[t] | ~p[L+t])",
    ][kind]
    return s.replace("p[L+t] ? c[t] : y[L+t]", alt)


def generate():
    for a, b, c in product(range(6), repeat=3):
        if (a, b, c) == (1, 1, 0):
            continue
        p = [[0, a, 4, b, c, 2, 0, 4], 0]
        yield p, build(*p)
    for b, c, kind in product([0, 1, 4], [0, 1, 4], range(1, 4)):
        p = [[0, 1, 4, b, c, 2, 0, 4], kind]
        yield p, build(*p)
