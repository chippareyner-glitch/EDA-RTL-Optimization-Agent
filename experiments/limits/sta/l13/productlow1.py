"""Move a product of decoded data clauses into all four low rows."""

from itertools import product
from random import Random
from run13 import parent

CASE = 1
HYPOTHESIS = "低四行也使用由两个禁用条件和一个组选信号组成的或与式，让高四行已有的负极性译码可以复用。"
GUARD = (
    "组选信号必须恰好覆盖两个移位量。ctrl[2] 无效时选择低组，有效时低组不能干扰高组选择。全量穷举。"
)
WIN = "复用禁用条件时，还要把组外的数据视为零，检查总的译码数。"
MISS = "额外组选信号及或与门抵消负极性译码的复用，保留低位与或式。"


def build(pair, op, pin, order, side):
    a, b, hit = [
        (0, 2, "~ctrl[0]"),
        (1, 3, "ctrl[0]"),
        (0, 1, "~ctrl[1]"),
        (2, 3, "ctrl[1]"),
        (1, 2, "(ctrl[0] ^ ctrl[1])"),
        (0, 3, "(ctrl[0] ~^ ctrl[1])"),
    ][pair]
    c, d = sorted(set(range(4)) - {a, b})
    if order & 1:
        a, b = b, a
    if order & 2:
        c, d = d, c
    k = lambda i: "(* keep *) " if pin >> i & 1 else ""
    code = f"    {k(2)}wire hit = {hit};\n"
    for i in range(4):
        p = f"((n{a} | in[{i+a}]) & (n{b} | in[{i+b}]))"
        m = f"((d{c} & in[{i+c}]) | (d{d} & in[{i+d}]))"
        n = f"((n{c} | in[{i+c}]) & (n{d} | in[{i+d}]))"
        l = [f"{p} & hit", f"hit & {p}", f"{p} & (hit & ~s)", f"s | (hit & {p})"][op]
        h = [f"s | {m}", f"s | (~hit & {n})", f"~hit & {n}", m][side]
        if op != 3 and side > 1:
            continue
        code += f"    {k(0)}wire l{i} = ~({l});\n    {k(1)}wire h{i} = ~({h});\n"
    s = parent(1)
    return s[: s.index("    wire l0")] + code + s[s.index("    wire pair") :]


def generate():
    for t in product(range(6), [0, 1, 2], [0, 2, 3, 7], [0, 3], range(2)):
        yield t, build(*t)
    r = Random(131)
    for _ in range(130):
        p = [r.randrange(6), 3, r.randrange(8), r.randrange(4), r.randrange(4)]
        yield p, build(*p)
