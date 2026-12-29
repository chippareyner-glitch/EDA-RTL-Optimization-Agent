"""Restructure the accumulator control only, keeping the new feedback polarity."""

from trimgen5 import build as arithmetic, GUARD
from itertools import product
from random import Random

CASE = 5
OBSERVED = "数据第 8 位保持反相，状态低两位也反相，下一活动位复用 go，再省 0.133 µm²。"
HYPOTHESIS = (
    "保留新的反馈极性，让下一拍的活动位与装载、等待条件共享。单独测量控制位极性对两条路径的影响。"
)
WIN = "反馈位调整后联合评估控制转移和等待条件，尤其关注大量使用的门控项。"
MISS = "改变控制逻辑会打乱已优化的进位传播，沿用原状态编码。"


def build(pol, go, hold, lead, keep, pos):
    s = arithmetic(256, pos, 33, 0, 0).replace("STATE_INV = 3'd0;", f"STATE_INV = 3'd{pol};")
    k = lambda i: "(* keep *) " if keep >> i & 1 else ""
    a = s.index("    wire go =")
    b = s.index("    wire [9:0] prev")
    x = ["more | ~tail | valid_in", "~valid_out | valid_in", "~(tail & ~more & ~valid_in)"][go]
    y = ["more | ~go", "more | (tail & ~valid_in)", "more | (valid_out & ~valid_in)"][hold]
    z = [
        "~tail | (~more & valid_in)",
        "~tail | (valid_out & valid_in)",
        "go & ~(tail & more)",
        "more ? ~tail : go",
    ][lead]
    s = s[:a] + f"""    {k(0)}wire go = {x};
    {k(1)}wire retain = {y};
    {k(2)}wire next_more = {z};
""" + s[b:]
    return s.replace(
        "{~tail | (~more & valid_in), more & ~tail, pair_done}", "{next_more, more & ~tail, pair_done}"
    )


def generate():
    for p in product(range(8), [0, 1], range(3), range(4), [0], [158]):
        yield p, build(*p)
    r = Random(1459)
    for _ in range(193):
        p = [
            r.choice([0, 0, r.randrange(8)]),
            r.randrange(3),
            r.randrange(3),
            r.randrange(4),
            r.randrange(8),
            r.choice([158, 158, 94, 222]),
        ]
        yield p, build(*p)
