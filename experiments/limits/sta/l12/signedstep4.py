"""Pass the trial difference across multiple quotient steps, including strict ties."""

from itertools import product
from run12 import parent

CASE = 4
HYPOTHESIS = "把中间试减差值和商位传给下一级，由该级选择加回或继续减，减少逐级恢复余数的选择器。"
GUARD = "每一步必须截断到八位，等于除数时商位取零。差为零且上一级未减时须单独处理，除数为零时两个输出都为零。"
WIN = "跨级保留差值时，必须为严格比较的相等分支保留恢复信息。"
MISS = "跨级符号判断需要两个零检测和可变加减控制，继续采用每级独立的商位比较。"


def build(start, stop, neg, adder, order):
    s = parent(4)
    s = s.replace(
        "    generate",
        """    // z holds the low byte of the trial difference, even if it is
    // not taken. The pair (z,q) distinguishes zero from positive 256.
    wire [7:0] z [0:8];
    wire [7:0] minus_b = -B;
    generate""",
        1,
    )
    # Open the block with a conventional strict comparison.
    s = s.replace(
        f"assign rem[{start}] = x ^ ({{8{{take}}}} & delta);", f"assign z[{start}] = x ^ delta;"
    )
    a = s.index(f"    begin : stage{start-1}")
    b = s.index(f"    begin : stage{stop-1}") if stop else s.index("    endgenerate")
    body = ""
    for i in range(start - 1, stop - 1, -1):
        operand = "take ? minus_b : B" if neg else "B ^ {8{take}}"
        seed = "1'b0" if neg else "take"
        body += f"""    begin : stage{i}
        wire take = q[{i+1}];
        wire [7:0] prev = z[{i+1}];
        wire hi = prev[7];
        wire [7:0] x = {{prev[6:0], A[{i}]}};
        wire [7:0] y = {operand};
        wire [8:0] trial;
"""
        if adder == 0:
            body += f"        assign trial = {{1'b0,x}} + y + {seed};\n"
        else:
            expr = ["", "toggle[t] ? x[t] : y[t]", "(x[t] & y[t]) | ((x[t] | y[t]) & c[t])"][adder]
            body += f"""        wire [8:0] c;
        wire [7:0] toggle = y ^ c[7:0];
        assign c[0] = {seed};
        genvar t;
        for (t=0; t<8; t=t+1) begin : adder
            assign c[t+1] = {expr};
        end
        assign trial = {{c[8],x ^ toggle}};
"""
        eq = (
            "(~take & ~|prev) | (take & hi) | (trial[8] & (hi | take) & nz)"
            if not order
            else "take ? (hi | (trial[8] & nz)) : ((~|prev) | (hi & trial[8] & nz))"
        )
        body += f"""        assign z[{i}] = trial[7:0];
        wire nz = |trial[7:0];
        assign q[{i}] = {eq};
    end

"""
    return (
        s[:a] + body + f"    assign rem[{stop}] = q[{stop}] ? z[{stop}] : (z[{stop}] + B);\n" + s[b:]
    )


def generate():
    for a, b in [(8, 0), (8, 6), (2, 0), (6, 3)]:
        for n, o, m in product(range(2), range(3), range(2)):
            p = (a, b, n, o, m)
            yield p, build(*p)
