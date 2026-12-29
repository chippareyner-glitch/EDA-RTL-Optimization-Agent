"""Repartition the carry read by the shared quotient and shift strobes."""

from lowctrl8 import build as tail, GUARD
from itertools import product
from random import Random

CASE = 8
HYPOTHESIS = (
    "写回重新分组后，两条最长路径都经过进位判定。联调高段生成项与全传播条件，允许逐位取异或传播。"
)
WIN = "只在已被高段生成项覆盖的位更换传播条件，重新测量共享写回信号。"
MISS = "当前写回下商位计算仍以两位低段和六位高段的原配置最优。"


def build(cut, mask, orient, attr, form):
    s = tail(2, 0, 0, 0, 1)
    a = s.index("    (* keep *) wire gl")
    b = s.index("    // CO is", a)
    k = lambda i: "(* keep *) " if attr >> i & 1 else ""
    g = f"g[{cut}]"
    for j in range(cut + 1, 8):
        g = f"(p[{j}] & (g[{j}] | ({g})))" if orient >> j & 1 else f"(g[{j}] | (p[{j}] & ({g})))"
    p = " & ".join(
        f"(r[{j}] ^ NEG_DIVISOR[{j}])" if mask >> j & 1 else f"p[{j}]" for j in reversed(range(cut, 8))
    )
    if not mask:
        p = f"&p[7:{cut}]"
    body = f"""    {k(0)}wire gl = carry[{cut}];
    {k(1)}wire gh = {g};
    {k(2)}wire ph = {p};
"""
    s = s[:a] + body + s[b:]
    m = (1 << cut) - 1
    s = s.replace("8'd3;", f"8'd{m};")
    return s.replace(
        "(ph & gl) | gh;", ["(ph & gl) | gh;", "(ph | gh) & (gl | gh);", "gh | (gl & ph);"][form]
    )


def generate():
    for i, m in product(range(64), range(3)):
        p = [2, i * 4, 200, 7, m]
        yield p, build(*p)
    r = Random(13188)
    for _ in range(135):
        c = r.choice([2, 2, 2, 3, 4])
        p = [
            c,
            r.choice([0, 0, 0, 0, r.randrange(256)]),
            r.choice([200, 200, 200, r.randrange(256)]),
            r.randrange(8),
            r.randrange(3),
        ]
        yield p, build(*p)
