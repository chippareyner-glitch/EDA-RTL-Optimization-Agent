"""Share exact-zero and directed-rounding terms between sign and first carry."""

from itertools import product
from random import Random
from run13 import parent

CASE = 2
HYPOTHESIS = "精确零的符号和向下舍入共用模式译码，并在精确零检测与首进位间共享舍入残值非零条件。"
GUARD = (
    "非法模式的数值仍全 X，符号的向下舍入条件必须检查模式三位。首位半值判断独立保留，参数分支不变。"
)
WIN = "将窄控制端和长进位端联合优化，区分可忽略非法模式的数值端与始终可见的符号端。"
MISS = "共享精确零译码未能减小两条流程的加权代价，保留原有表达。"


def build(mode, sign, zero, keep):
    s = parent(2)
    k = lambda i: "(* keep *) " if keep >> i & 1 else ""
    a = s.index("    wire advance =")
    b = s.index("    wire up =")
    exp = [
        "m1 ? (residue & (m0 ^ sign_i)) : (~m0 & r)",
        "(~m1 & ~m0 & r) | (residue & ((down & sign_i) | (m1 & m0 & ~sign_i)))",
        "(residue & (down ? sign_i : (m1 & ~sign_i))) | (~m1 & ~m0 & r)",
        "(~m0 & (m1 ? (sign_i & residue) : r)) | (m0 & m1 & ~sign_i & residue)",
        "(m1 & m0 & residue & ~sign_i) | (m1 & ~m0 & residue & sign_i) | (~m1 & ~m0 & r)",
        "(residue & m1) ? (m0 ^ sign_i) : (~m0 & r)",
        "m0 ? (m1 & ~sign_i & residue) : (m1 ? (sign_i & residue) : r)",
        "(~m1 & ~m0 & r) | ((m0 ^ sign_i) & (m1 & residue))",
    ][mode]
    s = s[:a] + f"""    {k(0)}wire down = ~m2 & m1 & ~m0;
    {k(1)}wire residue = r | s;
    {k(2)}wire advance = {exp};
""" + s[b:]
    x = ["~|{x, r, s}", "~(residue | (|x))", "(~|x) & ~residue", "~|{x,residue}"][zero]
    y = [
        "cancel ? down : sign_i",
        "(sign_i & ~cancel) | (down & cancel)",
        "(down | ~cancel) & (sign_i | cancel)",
        "sign_i ^ (cancel & (down ^ sign_i))",
    ][sign]
    s = s[: s.index("    assign exact_zero_o")] + f"""    assign exact_zero_o = {x};
    {k(3)}wire cancel = exact_zero_o & effective_subtraction_i;
    assign sign_o = {y};
endmodule
"""
    return s


def generate():
    for p in product(range(8), range(4), range(4), [0, 3]):
        yield p, build(*p)
    r = Random(132)
    for _ in range(110):
        p = [r.randrange(i) for i in [8, 4, 4, 16]]
        yield p, build(*p)
