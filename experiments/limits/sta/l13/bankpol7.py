"""Invert output or last correction columns, minimizing explicit inversion cost."""

from outfix7 import build as fixed, GUARD
from itertools import product
from random import Random
import re

CASE = 7
HYPOTHESIS = "只在部分块存储反码。让每块的最后一级修正与输出寄存器取相反极性，复测保持门和逆变器。"
WIN = "测量各块的寄存极性后，保留所有输出位负极性和显式反馈。"
MISS = "互补存储让修正级多出反相路径，继续采用输出统一负极性。"


def build(mask, strobe, form, keep, split, flag):
    s = fixed(strobe, split, 7, 0, 1, flag)
    bits = sum((511 if j == 7 else 255) << (8 * j) for j in range(8) if mask >> j & 1)
    for j in range(8):
        if mask >> j & 1:
            continue
        a = s.index(f"begin : chunk{j}")
        b = s.index("            assign last_sum", a)
        s = s[:a] + re.sub(r"r3 <= ([^;]*);", lambda m: "r3 <= ~(" + m[1] + ");", s[a:b]) + s[b:]
    a = s.index("        assign result =")
    b = s.index("        always @(posedge clk or negedge rst_n) begin", a)
    k = lambda i: "(* keep *) " if keep >> i & 1 else ""
    s = s[:a] + f"""        localparam [64:0] POLARITY = 65'h{bits:x};
        {k(0)}wire [64:0] old_value = ~result_q;
        {k(1)}wire [64:0] next_value = last_sum;
        assign result = result_q ^ POLARITY;
""" + s[b:]
    s = s.replace("result_q <= ~65'd0;", "result_q <= POLARITY;")
    i = s.index("                result_q <=", s.index("o_en <= valid[2];"))
    expr = [
        "~(({65{retain}} & old_value) | ({65{sample}} & next_value))",
        "~(({65{sample}} | old_value) & ({65{retain}} | next_value))",
        "~(sample ? next_value : old_value)",
    ][form]
    return s[:i] + f"                result_q <= {expr}" + s[s.index(";", i) :]


def generate():
    for m, st, f, k in product([0, 128, 192, 254, 255, 127, 240, 252], range(2), [0, 1], [0, 1, 3]):
        p = [m, st, f, k, 4, 32]
        yield p, build(*p)
    r = Random(1373)
    for _ in range(91):
        p = [
            r.randint(0, 255),
            r.randrange(2),
            r.randrange(3),
            r.randrange(4),
            r.choice([3, 4, 5]),
            r.choice([32, 48]),
        ]
        yield p, build(*p)
