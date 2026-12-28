"""Move the late first carry out of the longest reduction at the high outputs."""

from random import Random
from itertools import product
from run12 import parent

CASE = 2
HYPOTHESIS = (
    "两条最长路径都经舍入首进位到第 23 位，只改写高位的全一归约，尝试把迟到的首进位推到最后一级。"
)
GUARD = "每个高位的使能仍为首进位与所有低位全一的交集。最低位半值、非法模式的全 X 和参数分支保持不变。"
WIN = "在最长输出相同的场合，可仅对末端几位预生成全一条件，保留低位共用的进位。"
MISS = "提前计算高位全一条件所需的额外归约门抵消了时序收益，保留原有高位进位。"


def build(lo, split, join, mode, keep):
    s = parent(2)
    rhs = [
        f"prop15 & (&x[{split-1}:15])",
        f"prop8 & (&x[{split-1}:8])",
        f"&x[{split-1}:1]",
        f"shared & (&x[{split-1}:6])",
    ][join]
    attr = lambda i: "(* keep *) " if keep >> i & 1 else ""
    a = s.index(f"        wire c{lo} =")
    b = s.index("        assign y[1]")
    top = f"        {attr(0)}wire high_all = {rhs};\n"
    for i in range(lo, 24):
        tail = f"(&x[{i-1}:{split}])" if i > split else "1'b1"
        expr = [
            f"first & (high_all & {tail})",
            f"high_all & (first & {tail})",
            f"&{{{tail},high_all,first}}",
            f"~(~first | ~high_all | ~{tail})",
        ][mode]
        top += f"        {attr(1)}wire c{i} = {expr};\n"
    return s[:a] + top + s[b:]


def generate():
    for lo, join, keep in product(range(18, 24), range(4), range(4)):
        p = [lo, lo, join, 0, keep]
        yield p, build(*p)
    r = Random(122)
    for _ in range(175):
        lo = r.randrange(17, 24)
        p = [lo, r.randrange(16, lo + 1), r.randrange(4), r.randrange(4), r.randrange(4)]
        yield p, build(*p)
