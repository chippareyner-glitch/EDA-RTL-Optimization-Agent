"""Compute the final accumulator carry from the group signals, bypassing c[5:6]."""

from itertools import product
from random import Random
from run12 import parent

CASE = 5
HYPOTHESIS = "两个流程都等第 8 位和。用中段和高段生成与传播直接合成最终进位，跳过第 5、6 位串行进位。"
GUARD = "只在有效累加可能有进位，保留复位、装载和保持逻辑。高位选用原始传播时，生成项仍由活动位约束。"
WIN = "末级进位单独展开，其他和位仍共用旧的进位链。"
MISS = "旁路中间两级增加了高位传播的负载和逻辑，末级依旧复用原进位。"


def build(upper, lower, bit, mode, join, keep):
    s = parent(5)
    attr = lambda i: "(* keep *) " if keep >> i & 1 else ""
    s = s.replace("wire pass8 = &p[7:6]", f"wire pass8 = &{['p','raw_p','half_sum'][upper]}[7:6]")
    p5 = ["p[5]", "raw_p[5]", "half_sum[5]"][bit]
    high = [
        "gen8 | (pass8 & g[5])",
        "(gen8 | pass8) & (gen8 | g[5])",
        "g[7] | (raw_p[7] & (g[6] | (raw_p[6] & g[5])))",
    ][join]
    through = [f"pass8 & {p5}", "&raw_p[7:5]", "&p[7:5]"][lower]
    expr = [
        "top_g | (top_p & c[5])",
        "(top_g | top_p) & (top_g | c[5])",
        "top_g | (top_p & gen5) | (top_p & pass5 & c[2])",
        "(top_g | (top_p & gen5)) | ((pass5 & top_p) & c[2])",
        "top_g | (top_p & (gen5 | c[2])) & (gen5 | pass5)",
        "top_g | (top_p & gen5) | ((&raw_p[7:2]) & c[2])",
    ][mode]
    return s.replace(
        "    wire co = gen8 | (pass8 & c[6]);",
        f"""    {attr(0)}wire top_g = {high};
    {attr(1)}wire top_p = {through};
    {attr(2)}wire co = {expr};""",
    )


def generate():
    for upper, mode, bit, keep in product(range(3), range(6), range(2), [0, 3, 7]):
        p = [upper, 0, bit, mode, 0, keep]
        yield p, build(*p)
    r = Random(1255)
    for _ in range(120):
        p = [r.randrange(z) for z in (3, 3, 3, 6, 3, 8)]
        yield p, build(*p)
