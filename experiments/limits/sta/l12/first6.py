"""Joint polarity, retention and reset forms for the lowest stack word."""

from itertools import product
from random import Random
from run12 import parent

CASE = 6
HYPOTHESIS = "首槽复位时必须清零，其余槽允许覆盖。独立选择首槽极性，将清零并入写数据或写门控。"
GUARD = "EN 为零保持所有槽，复位只在 EN 为一时更新首槽，FULL 保持。其他槽只覆盖未占用位置。"
WIN = "读端路径经过首槽时，把该槽的复位、读极性和写使能放在一组搜索。"
MISS = "首槽极性和复位门控的净收益没有超过双流程基线，保留先前的写控制。"


def build(inv, kind, order, hold, write):
    s = parent(6)
    name = "inverted" if inv else "slot0"
    if not inv:
        s = s.replace("reg [3:0] inverted,", "reg [3:0] slot0,").replace(
            "    wire [3:0] slot0 = ~inverted;\n", ""
        )
    neg = "~" if inv else ""
    attr = lambda i: "(* keep *) " if hold >> i & 1 else ""
    if order & 1:
        s = s.replace(
            "({4{EMPTY}} & slot0) | ({4{levels[2]}} & slot3)",
            "({4{levels[2]}} & slot3) | ({4{EMPTY}} & slot0)",
        )
    if order & 2:
        s = s.replace("~part0 | ~part1", "~(part1 & part0)")
    if order & 4:
        s = s.replace("~(~rd1)", "rd1").replace("~(~rd2)", "rd2")
    s = s.replace("wire keep0 =", attr(0) + "wire keep0 =").replace(
        "wire [3:0] part0 =", attr(1) + "wire [3:0] part0 ="
    )
    if write & 1:
        s = s.replace("w3 = EN & ~FULL", "w3 = EN & ~full_now")
    if write & 2:
        s = s.replace("({4{w2}} & ~dataIn) | ({4{~w2}} & inv2)", "w2 ? ~dataIn : inv2")
    if write & 4:
        s = s.replace("w1 ? ~dataIn : inv1", "({4{w1}} & ~dataIn) | ({4{~w1}} & inv1)")
    a = s.index("        inverted <=")
    b = s.index("        inv1 <=")
    comp = "" if inv else "~"
    on = "EN & ~Rst & EMPTY"
    expr = [
        f"{neg}(({{4{{{on}}}}} & dataIn) | ({{4{{keep0}}}} & slot0))",
        f"{comp}(({{4{{~({on})}}}} | ~dataIn) & ({{4{{~keep0}}}} | ~slot0))",
        f"keep0 ? {name} : {neg}(dataIn & {{4{{~Rst}}}})",
        f"{neg}((slot0 & {{4{{keep0}}}}) | (dataIn & {{4{{{on}}}}}))",
        f"{neg}(EN ? (Rst ? 4'd0 : EMPTY ? dataIn : slot0) : slot0)",
        f"{neg}(({{4{{~EN | ~Rst}}}}) & ((EN & EMPTY) ? dataIn : slot0))",
    ][kind]
    return s[:a] + f"        {name} <= {expr};\n" + s[b:]


def generate():
    for inv, kind, order, write in product(range(2), range(6), range(4), range(4)):
        p = [inv, kind, order, 0, write]
        yield p, build(*p)
    r = Random(1206)
    for _ in range(137):
        p = [r.randrange(j) for j in (2, 6, 8, 4, 8)]
        yield p, build(*p)
