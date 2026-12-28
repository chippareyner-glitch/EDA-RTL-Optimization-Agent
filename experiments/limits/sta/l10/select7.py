"""Enable one early correction bit in independently chosen blocks."""

from random import Random
from early7 import build as split, GUARD

CASE = 7
HYPOTHESIS = "对每个非首块分别决策是否在第二拍修正一位，穷举七块的 128 种分配，并复查组传播寄存位置。"
WIN = "只提前修正部分块的最低位，以两条流程合并的收益选择。"
MISS = "无需对所有块做独立分配，保留连续前缀的分界。"


def build(bits, flags, mask, form):
    widths = [bits >> i & 1 for i in range(7)]
    s = split(widths, 0, 0)
    for j in range(1, 7):
        a = s.index("            reg [7:0] r2, r3;", s.index(f"begin : chunk{j}"))
        a = s.index("\n", a) + 1
        b = s.index(
            "            (* keep *) wire block_g =" if j in (4, 6) else "            wire cout =", a
        )
        decl = (
            """            reg propagate;
            always @(posedge clk) propagate <= &p;
"""
            if flags >> j - 1 & 1
            else "            (* keep *) wire propagate = &r1[7:0];\n"
        )
        s = s[:a] + decl + s[b:]
    s = s.replace("8'h6e;", f"8'h{mask:02x};")
    if form:
        s = s.replace("wire pass_low = &r1[0:0];", "wire pass_low = r1[0];")
        for j in range(1, 8):
            prev = f"chunk{j-1}.cout"
            if form >> j - 1 & 1:
                s = s.replace(
                    f"low_fix[0] = r1[0] ^ {prev}",
                    f"low_fix[0] = ({prev} | r1[0]) & ~({prev} & r1[0])",
                )
    return s


def generate():
    for i in range(128):
        p = (i, 15, 110, 0)
        yield p, build(*p)
    r = Random(117)
    for _ in range(112):
        p = (
            r.choice([31, 31, 31, 7, 15, 23, 47, 55]),
            r.choice([7, 15, 15, 31, 23, r.randrange(64)]),
            r.choice([110, 110, 110, 46, 78, 106, 94]),
            r.choice([0, 0, 0, 127, r.randrange(128)]),
        )
        yield p, build(*p)
