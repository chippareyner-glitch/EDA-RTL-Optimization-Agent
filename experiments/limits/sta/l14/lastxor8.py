"""Make the high difference conditional on a preselected carry or a late XOR."""

from repack8 import build as shared, GUARD
from itertools import product
from random import Random

CASE = 8
OBSERVED = "下一进位单独预判未能提分。两条路径维持 566 ps，面积比最佳多 0.133 µm²。"
HYPOTHESIS = "两流程同等等待 SR[14]。用第 5 位进位两种取值预计算第 6 位差，或者单独组织第 6 位进位，再联合选择末拍与移位臂。"
WIN = "晚进位只访问相邻两位时，可将差值分成两条短的候选臂，保留未试减时的原值。"
MISS = "末两位的预判需要额外选择门，一次性计算和写回仍更紧凑。"


def build(carry, shape, where, keep, top):
    s = shared(0, 0, 1, 18, 7, 0)
    k = lambda i: "(* keep *) " if keep >> i & 1 else ""
    expr = [
        "carry[6]",
        "g[5] | (p[5] & carry[5])",
        "p[5] & (g[5] | carry[5])",
        "carry[5] ? p[5] : g[5]",
        "(r[5] ^ NEG_DIVISOR[5]) ? carry[5] : r[5]",
    ][carry]
    v = [
        "pair6 ^ last_c",
        "r[6] ^ (NEG_DIVISOR[6] ^ last_c)",
        "NEG_DIVISOR[6] ^ (r[6] ^ last_c)",
        "carry[5] ? (pair6 ^ p[5]) : (pair6 ^ g[5])",
        "(pair6 ^ g[5]) ^ ((r[5] ^ NEG_DIVISOR[5]) & carry[5])",
    ][shape]
    a = s.index("    wire before7")
    body = f"""    {k(0)}wire pair6 = r[6] ^ NEG_DIVISOR[6];
    {k(1)}wire last_c = {expr};
    {k(2)}wire last_diff = {v};
"""
    s = s[:a] + body + s[a:].replace("sub[6]", "last_diff")
    d = "top_g" if top else "gh"
    pat = "((stay & gh & last_diff) | (tail_zero & r[6]))"
    y = [
        f"((stay & {d} & last_diff) | (tail_zero & r[6]))",
        f"(stay & (({d} & last_diff) | (~CO & r[6])))",
        f"((stay & last_diff & {d}) | (tail_zero & r[6]))",
        "((tail_one & last_diff) | (tail_zero & r[6]))",
    ][where]
    return s.replace(pat, y)


def generate():
    for p in product(range(5), range(3), range(4), [0, 1, 2, 4], [0]):
        yield p, build(*p)
    r = Random(14824)
    for _ in range(118):
        p = [r.randrange(5), r.randrange(3, 5), r.randrange(4), r.randrange(8), r.randrange(2)]
        yield p, build(*p)
