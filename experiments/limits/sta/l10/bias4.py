"""Evaluate a shared strict threshold for the low comparator bits."""

from random import Random
from div_low import build as prior

CASE = 4
HYPOTHESIS = "在九级前只计算一次 B 低段加一，严格大于改为与带溢出的阈值比较。"
GUARD = "低段全一时比较必假。减法本身使用原 B，保留最高位强制试减、逐级截断及零除数掩码。"
WIN = "相同阈值多次出现时，比较常数偏移可与迭代级分离。"
MISS = "偏置只影响低段，额外的门和溢出控制未获益，停止扩展该参数。"


def build(w, t, comp, keep, style, inv):
    s = prior(w, 0, 0, 0)
    attr = lambda i: "(* keep *) " if keep >> i & 1 else ""
    defs = f"""    {attr(0)}wire [{t}:0] bias = {{1'b0,B[{t-1}:0]}} + 1'b1;
    {attr(1)}wire [{t-1}:0] nb = ~bias[{t-1}:0];
"""
    s = s.replace("    generate", defs + "    generate")
    cond = [
        f"x[{t-1}:0] >= bias[{t-1}:0]",
        f"(~x[{t-1}:0]) <= nb",
        f"(x[{t-1}:0] + {{1'b0,nb}} + 1'b1) >> {t}",
    ][comp]
    expr = f"~bias[{t}] & ({cond})"
    if inv:
        expr = f"~(bias[{t}] | ~({cond}))"
    s = s.replace("assign d[0] = 0;", f"{attr(2)}wire strict_low = {expr};\n        assign d[0] = 0;")
    use = ["(x[i] ^ B[i]) ? x[i] : d[i]", "g[i] | (p[i] & d[i])", "p[i] & (g[i] | d[i])"][style]
    return s.replace(
        "assign d[i+1] = (x[i] ^ B[i]) ? x[i] : d[i];",
        f"assign d[i+1] = (i+1 == {t}) ? strict_low : ({use});",
    )


def generate():
    rng = Random(1004)
    for _ in range(100):
        w = rng.choice([4, 5, 5, 6])
        k = (
            w,
            rng.randint(2, w),
            rng.randrange(3),
            rng.randrange(8),
            rng.randrange(3),
            rng.randrange(2),
        )
        yield k, build(*k)
