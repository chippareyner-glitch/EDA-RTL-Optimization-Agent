"""Compute late sum carries in parallel with the low trial carry."""

from random import Random
from run11 import parent

CASE = 8
HYPOTHESIS = "第十轮两条最长路径都通向同一余数位。在差值的中高段旁路低位进位，独立复用商位比较的低段。"
GUARD = "复位后除数可为 X，低两级仍为与或进位。只旁路差位路径，保留高位裁减条件、商位和空闲保持。"
WIN = "关键路径移至差位时，在比较段分界处保留低段进位并行计算，再复测写回门型。"
MISS = "重新计算组进位增加的面积和扇出过大，转试按位平衡写回。"


def build(stop, start, form, keep, replace, orient):
    s = parent(8)
    k = lambda i: "(* keep *) " if keep >> i & 1 else ""
    a = s.index("        assign carry[t+1]")
    b = s.index("    (* keep *) wire gh")
    chain = f"g[{start}]"
    for j in range(start + 1, stop):
        if orient >> j & 1:
            chain = f"(p[{j}] & (g[{j}] | {chain}))"
        else:
            chain = f"(g[{j}] | (p[{j}] & {chain}))"
    sel = [
        "gen_mid | (pass_mid & seed)",
        "(pass_mid & seed) | gen_mid",
        "pass_mid ? seed : gen_mid",
        "(pass_mid | gen_mid) & (seed | gen_mid)",
    ][form]
    term = "(r ^ NEG_DIVISOR)" if form == 2 else "p"
    body = f"""        if (t == {stop-1}) begin : shortcut
            wire seed = carry[{start}];
            {k(0)}wire gen_mid = {chain};
            {k(1)}wire [7:0] through = {term};
            {k(2)}wire pass_mid = &through[{stop-1}:{start}];
            {k(3)}wire next_carry = {sel};
            assign carry[t+1] = next_carry;
        end else begin : single_bit
            localparam [7:0] MAJORITY = 8'd{replace};
            assign carry[t+1] = MAJORITY[t] ? (g[t] | (p[t] & carry[t])) :
                                (delta[t] ? r[t] : NEG_DIVISOR[t]);
        end
    end
    (* keep *) wire gl = carry[2];
"""
    return s[:a] + body + s[b:]


def generate():
    r = Random(1108)
    for stop in range(4, 7):
        for start in range(1, stop - 1):
            for f in range(4):
                for k in [0, 1, 4, 5]:
                    p = (stop, start, f, k, 3, 0)
                    yield p, build(*p)
    for _ in range(127):
        stop = r.choice([5, 6, 6])
        p = (
            stop,
            r.randint(2, stop - 2),
            r.randrange(4),
            r.randrange(16),
            r.choice([3, 3, 7, 15, 31, 63]),
            r.randrange(64),
        )
        yield p, build(*p)
