"""Special-case the divisor sign bit and the load control near conditional negation."""

from itertools import product
from random import Random
from tailbit8 import build as terminal

CASE = 8
HYPOTHESIS = (
    "负除数的最高位可从输入符号和低七位非零直接得到。尝试与被除数最高位及符号寄存器装载共享控制。"
)
GUARD = "signed 且除数负时直接存原码，其余情况存补码。负零回绕、最小负数、实时 sign 与符号寄存器复位都要保留。"
WIN = "按实际装载使能比较各个最高位表达，检查简化后是否优于当前方案。"
MISS = "最高位单独处理没有净增益，保留通用条件补码逻辑。"


def build(op, div, sign, hold, mux):
    s = terminal(0, 1, 1, 0, 1, 4, 0)
    attr = lambda i: "(* keep *) " if hold >> i & 1 else ""
    val = [
        "neg_d[7]",
        "use_raw | (divisor[7] ^ nonzero)",
        "divisor[7] ? (sign | ~nonzero) : nonzero",
        "(divisor[7] & (sign | ~nonzero)) | (~divisor[7] & nonzero)",
        "divisor[7] ^ (nonzero & ~use_raw)",
    ][op]
    s = s.replace(
        "    wire [7:0] abs_in =",
        f"""    {attr(0)}wire use_raw = sign & divisor[7];
    {attr(1)}wire nonzero = |divisor[6:0];
    wire [7:0] neg_d = conditional_neg(divisor, ~use_raw);
    {attr(2)}wire top_d = {val};
    wire [7:0] abs_in =""",
    )
    a = "if (initiate) NEG_DIVISOR <= conditional_neg(divisor, ~(sign & divisor[7]));"
    b = (
        "if (initiate) NEG_DIVISOR <= {top_d,neg_d[6:0]};"
        if not mux
        else "NEG_DIVISOR <= ({8{initiate}} & {top_d,neg_d[6:0]}) | ({8{~initiate}} & NEG_DIVISOR);"
    )
    s = s.replace(a, b)
    if div:
        s = s.replace("dividend[7] & (~sign | ~|dividend[6:0])", "abs_in[7]")
    if sign:
        a = s.index("        if (rst) begin")
        b = s.index("        end\n", a) + len("        end\n")
        c = ""
        for j, expr in enumerate(["dividend[7]", "dividend[7] ^ divisor[7]"]):
            reg = ["neg_r", "neg_q"][j]
            val = [
                f"~rst & (load ? ({expr}) : {reg})",
                f"(initiate & ({expr})) | (~rst & ~load & {reg})",
                f"initiate ? ({expr}) : (~rst & {reg})",
            ][sign - 1]
            c += f"        {reg} <= {val};\n"
        s = s[:a] + c + s[b:]
    return s


def generate():
    for op, div, sign, hold in product(range(5), range(2), range(4), [0, 1, 3, 7]):
        p = [op, div, sign, hold, 0]
        yield p, build(*p)
    r = Random(1280)
    for _ in range(54):
        p = [r.randrange(n) for n in [5, 2, 4, 8]] + [1]
        yield p, build(*p)
