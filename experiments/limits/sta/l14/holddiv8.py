"""Re-express exact divisor hold through the occupied phase and tail strobes."""

from run14 import parent
from itertools import product

CASE = 8
OBSERVED = "除数保持条件用移位与末拍重新组合后，最优样本仍比上轮少 0.352 分。"
HYPOTHESIS = "保留除数的条件可以由移位、末拍与复位共同构造。单独合成保持和写入，比较触发器反馈极性。"
GUARD = "除数只在新交易装入时更新。所有其他拍与原版一样保持，包括复位、空闲和背压。复位前未知值由四态与归纳复验。"
WIN = "当装入和保持信号能由现有状态并行给出时，检查复合门映射和反馈寄存极性。"
MISS = "新保持译码抵消了反馈门型的收益，保留原始装入使能。"


def build(hold, inv, style, keep):
    s = parent(8)
    k = lambda i: "(* keep *) " if keep >> i & 1 else ""
    if inv:
        s = s.replace(
            "    reg [7:0] NEG_DIVISOR;",
            f"""    reg [7:0] divisor_q;
    {k(2)}wire [7:0] NEG_DIVISOR = ~divisor_q;""",
        )
    expr = [
        "rst | advance | stay",
        "rst | moving | stay",
        "~initiate",
        "rst | ~load",
        "rst | tag | ~opn_valid | res_valid",
        "rst | moving | last | ~opn_valid | res_valid",
        "rst | stay | tag",
    ][hold]
    s = s.replace(
        "    always @(posedge clk)",
        f"""    {k(0)}wire retain_div = {expr};
    {k(1)}wire [7:0] div_in = conditional_neg(divisor, ~(sign & divisor[7]));
    always @(posedge clk)""",
    )
    old = "if (initiate) NEG_DIVISOR <= conditional_neg(divisor, ~(sign & divisor[7]));"
    lhs = "divisor_q" if inv else "NEG_DIVISOR"
    v = [
        "({8{initiate}} & div_in) | ({8{retain_div}} & NEG_DIVISOR)",
        "({8{retain_div}} & NEG_DIVISOR) | ({8{initiate}} & div_in)",
        "({8{retain_div}} | div_in) & ({8{initiate}} | NEG_DIVISOR)",
        "retain_div ? NEG_DIVISOR : div_in",
    ][style]
    if inv:
        v = f"~({v})"
    return s.replace(old, f"{lhs} <= {v};")


def generate():
    for p in product(range(7), [0, 1], range(4), [0, 1, 2, 3, 7]):
        yield p, build(*p)
