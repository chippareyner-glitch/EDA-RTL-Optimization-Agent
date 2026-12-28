"""Combine reduction bounds with alternate majority and prefix forms."""

from random import Random
from bound8 import build as bounded, GUARD

CASE = 8
HYPOTHESIS = (
    "删除差值最高位后，试减判定线在两条流程中延时不一致。对高位逐位选择多数函数形式，减少进位串联。"
)
WIN = "差值裁位后需要重新选择比较器的生成项与传播项，检查两条流程最慢的端点。"
MISS = "仅裁去最高差值不能带来稳定收益，停止本轮试减改写。"


def build(cut, span, keep, sel, active, style, mask, flip, msb):
    s = bounded(cut, span, keep, style, sel, active)
    a = s.index("wire gh = ") + 10
    b = s.index(";", a)
    gh = f"g[{cut}]"
    for j in range(cut + 1, 8):
        gh = f"p[{j}] & (g[{j}] | ({gh}))" if mask >> j & 1 else f"g[{j}] | (p[{j}] & ({gh}))"
    s = s[:a] + gh + s[b:]
    if flip:
        s = s.replace("g[t] | (p[t] & carry[t])", "(g[t] | carry[t]) & p[t]")
    if msb:
        s = s.replace("{dividend[7] & (~sign | ~|dividend[6:0]), abs_in[6:0]}", "abs_in")
    return s


def generate():
    r = Random(118)
    for i in range(32):
        for style, act in [(0, 0), (0, 1), (3, 2)]:
            k = (2, 3, 39, 2, act, style, i * 8, 0, 0)
            yield k, build(*k)
    for _ in range(224):
        k = tuple(
            r.choice(v)
            for v in (
                [2, 2, 3, 3, 4],
                [3, 3, 3, 4, 5],
                [39, 39, 39, 7, 15, 47, 55, r.randrange(64)],
                [0, 2, 2, 2, 3],
                range(4),
                [0, 0, 1, 2, 3, 3],
                [0, 0, 248, r.randrange(32) * 8],
                range(2),
                range(2),
            )
        )
        yield k, build(*k)
