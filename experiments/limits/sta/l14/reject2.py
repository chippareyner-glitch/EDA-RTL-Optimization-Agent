"""Construct the first increment by ruling out independent failure conditions."""

from run14 import parent
from itertools import product
from random import Random

CASE = 2
OBSERVED = "舍入失败条件并行判断后，长路径增加 10.5 ps。"
HYPOTHESIS = (
    "把首进位的失败条件分成无残值、向零模式、方向不符。独立否决后合并，避免最晚控制串过多级选择。"
)
GUARD = (
    "最近偶数仅在 x[0] 为零时需要额外判断半值，不影响首进位。非法模式输出全 X，保留符号和精确零语义。"
)
WIN = "用互补条件并行判定不舍入的原因，将进位和最低输出分开使用。"
MISS = "并行否决节省的逻辑级数不足以抵消高扇入门成本。"


def build(dir, res, join, mask, lsb):
    s = parent(2)
    a = s.index("    wire advance")
    b = s.index("    wire up")
    k = lambda i: "(* keep *) " if mask >> i & 1 else ""
    z = ["~(s | r) | ~(m1 | r)", "~(r | (s & m1))", "~r & (~m1 | ~s)", "~(s | r) | (~m1 & ~r)"][res]
    d = [
        "(m1 & (sign_i ~^ m0)) | (~m1 & m0)",
        "(m1 & ~sign_i & ~m0) | (sign_i & m0) | (~m1 & m0)",
        "(m1 & ~sign_i) ^ m0",
        "(m1 & sign_i & m0) | (m1 & ~sign_i & ~m0) | (~m1 & m0)",
        "(m0 & (~m1 | sign_i)) | (~m0 & (m1 & ~sign_i))",
        "m1 ? (sign_i ~^ m0) : m0",
    ][dir]
    s = s[:a] + f"""    {k(0)}wire zero_residue = {z};
    {k(1)}wire wrong_mode = {d};
    {k(2)}wire advance = ~(zero_residue | wrong_mode);
""" + s[b:]
    u = [
        "x[0] & advance",
        "~(~x[0] | wrong_mode | zero_residue)",
        "~(zero_residue | ~x[0]) & ~wrong_mode",
        "~(wrong_mode | ~x[0]) & ~zero_residue",
    ][join]
    s = s.replace("(* keep *) wire first = x[0] & advance;", k(3) + "wire first = " + u + ";")
    if lsb:
        e = [
            "",
            "(x[0] | (advance & non_tie)) & ~first",
            "(x[0] & (zero_residue | wrong_mode)) | (~x[0] & non_tie & advance)",
            "(x[0] | non_tie) & (x[0] ^ advance)",
        ][lsb]
        s = s.replace("advance ? (~x[0] & non_tie) : x[0]", e)
    return s


def generate():
    for p in product(range(6), range(4), [0, 1], [3, 7, 8, 10, 11, 15], [0]):
        yield p, build(*p)
    r = Random(142)
    for _ in range(157):
        p = [r.randrange(i) for i in (6, 4, 4, 16, 4)]
        yield p, build(*p)
