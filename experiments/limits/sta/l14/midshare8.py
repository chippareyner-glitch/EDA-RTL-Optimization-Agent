"""Align the middle carry with the two three-bit kill groups."""

from killpair8 import build as paired, GUARD
from random import Random
from itertools import product

CASE = 8
OBSERVED = "共享中段生成项虽暂时落后 0.0469 分，但平均面积更小，保留到下一次写回对照。"
HYPOTHESIS = "高六位拆成两组三位阻断后，第 5 位进位和高段自行进位可以共用第 2 到 4 位的生成项。"
WIN = "对齐试减和商位比较的分组边界，逐一移除重复传播和生成逻辑。"
MISS = "第 5 位进位单独从第 1 位开始仍更有利，共享第 2 到 4 位增加前级负载。"


def build(mid, upper, gate, keep, forms, base):
    s = paired(7, 3, 0, base)
    a = s.index("    genvar t;")
    b = s.index("    // CO is also")
    k = lambda j: "(* keep *) " if keep >> j & 1 else ""

    def part(lo, mode):
        u = f"g[{lo}]"
        for i in (lo + 1, lo + 2):
            u = (
                f"(p[{i}] & (g[{i}] | {u}))"
                if mode >> (i - lo - 1) & 1
                else f"(g[{i}] | (p[{i}] & {u}))"
            )
        return u

    def merge(g, p, c, mode):
        return [f"{g} | ({p} & {c})", f"({p} | {g}) & ({g} | {c})", f"({p} & {c}) | {g}"][mode]

    eq = merge("mid_g", "~kill1", "gl", gate % 3)
    high = merge("top_g", "~kill0", "mid_g", gate // 3)
    body = f"""    {k(0)}wire gl = carry[2];
    {k(1)}wire mid_g = {part(2,mid)};
    {k(2)}wire top_g = {part(5,upper)};
    {k(3)}wire kill0 = ~(p[5] & p[6] & p[7]);
    {k(4)}wire kill1 = ~(p[2] & p[3] & p[4]);
    {k(5)}wire gh = {high};
    wire ph = ~(kill0 | kill1);
    genvar t;
    for (t=0;t<8;t=t+1) begin : arithmetic
        assign delta[t] = NEG_DIVISOR[t] ^ carry[t];
        if (t == 4) begin : shortcut
            assign carry[t+1] = {eq};
        end else begin : single_bit
            localparam [7:0] MAJORITY = 8'd{forms};
            assign carry[t+1] = MAJORITY[t] ? (g[t] | (p[t] & carry[t])) :
                                (delta[t] ? r[t] : NEG_DIVISOR[t]);
        end
    end
"""
    return s[:a] + body + s[b:]


def generate():
    for p in product(range(4), range(4), [0, 1, 3, 4], [24, 30, 0], [3], [2]):
        yield p, build(*p)
    r = Random(1488)
    for _ in range(142):
        p = [
            r.randrange(4),
            r.randrange(4),
            r.randrange(9),
            r.randrange(64),
            r.choice([3, 3, 3, 7, 15, 35]),
            r.randrange(4),
        ]
        yield p, build(*p)
