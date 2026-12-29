"""Revisit the two top bits when the final subtract value is known to be zero."""

from itertools import product
from random import Random
from crossbar8 import build as early, GUARD

CASE = 8
HYPOTHESIS = "最高位先移位后试减时，成功臂不必计算第 7 位。复用写商的使能，重排相邻两个写回端。"
WIN = "在最高位重排移位与试减，在次高位单独合并末拍使能。"
MISS = "最高位的商位扇出已经足够大，先保留跨层选择，不强制共用商使能。"


def build(hi, mid, form, keep):
    s = early(64, 1, 1, 0)
    tag = lambda i: "(* keep *) " if keep >> i & 1 else ""
    s = s.replace("(* keep *) wire before7", tag(0) + "wire before7").replace(
        "wire after7", tag(1) + "wire after7"
    )
    s = s.replace(
        "    always @(posedge clk)",
        f"""    {tag(2)}wire shift_one = advance & CO;
    {tag(3)}wire shift_zero = advance & ~CO;
    {tag(4)}wire tail_one = stay & CO;
    {tag(5)}wire tail_zero = stay & ~CO;
    always @(posedge clk)""",
    )
    s = s.replace("(advance & CO) | (stay & SR[1])", "shift_one | (stay & SR[1])")
    right = ["(after7 & CO)", "(shift_one & sub[6])", "(advance & (sub[6] & CO))"][hi % 3]
    left = ["(before7 & ~CO)", "((shift_zero & r[6]) | (tail_zero & r[7]))"][hi // 3]
    s = s.replace("(before7 & ~CO) | (after7 & CO)", left + " | " + right)
    v = [
        "(stay & next_r[6])",
        "((tail_one & sub[6]) | (tail_zero & r[6]))",
        "(stay & (r[6] ^ (delta[6] & CO)))",
        "(stay & ((r[6] & ~CO) | (sub[6] & CO)))",
    ][mid]
    s = s.replace("(stay & next_r[6])", v)
    if form:
        e = ["", "CO ? sub[5] : r[5]", "(sub[5] & CO) | (r[5] & ~CO)", "(sub[5] | ~CO) & (r[5] | CO)"][
            form
        ]
        s = s.replace("r[5] ^ (CO & delta[5])", e)
    return s


def generate():
    for hi, mid, form, k in product(range(6), range(4), range(4), [1, 5]):
        p = [hi, mid, form, k]
        yield p, build(*p)
    r = Random(138)
    for _ in range(79):
        p = [r.randrange(n) for n in (6, 4, 4, 64)]
        yield p, build(*p)
