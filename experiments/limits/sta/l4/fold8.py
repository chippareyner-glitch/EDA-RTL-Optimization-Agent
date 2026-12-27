"""Fold the idle hold into the shared remainder before selecting the shift."""

from step8 import build as step
from random import Random

CASE = 8


def build(cut, flag, form, mode, polarity, keep, msb, ctr):
    v = step(cut, 1, flag, form, ctr, keep & 3)
    a = v.index("    wire [7:0] next_r")
    b = v.index("    always", a)
    delta = "delta" if form else "(NEG_DIVISOR ^ carry[7:0])"
    if polarity:
        v = v[:a].replace("r | NEG_DIVISOR", "r ^ NEG_DIVISOR") + v[a:]
        a = v.index("    wire [7:0] next_r")
        b = v.index("    always", a)
    k = lambda n: "(* keep *) " if n & keep else ""
    expr = [
        f"r ^ ({{8{{use_sub}}}} & {delta})",
        "use_sub ? sub : r",
        "({8{use_sub}} & sub) | ({8{~use_sub}} & r)",
        "({8{use_sub}} & sub) | ({8{hold | ~CO}} & r)",
        "({8{use_sub}} & sub) | ({8{hold | (start_cnt & ~CO)}} & r)",
    ][mode]
    m = f"""    // When idle the unshifted remainder must be preserved.
    {k(4)}wire use_sub = start_cnt & CO;
    {k(8)}wire stay = hold | finish;
"""
    if mode:
        m += f"    wire [7:0] sub = r ^ {delta};\n"
    m += f"    {k(16)}wire [7:0] next_r = {expr};\n"
    v = v[:a] + m + v[b:]
    v = v[: v.index("                 (finish & next_r")] + """                 (stay & next_r[0]);
        SR[15:9] <= ({7{advance}} & next_r[6:0]) | ({7{stay}} & next_r[7:1]);
    end
endmodule
"""
    if msb & 1:
        v = v.replace(
            "wire [7:0] magnitude = conditional_neg(dividend, sign & dividend[7]);",
            """wire [7:0] abs_in = conditional_neg(dividend, sign & dividend[7]);
    wire [7:0] magnitude = {dividend[7] & (~sign | ~|dividend[6:0]), abs_in[6:0]};""",
        )
    if msb & 2:
        v = v.replace(
            "    always @(posedge clk)",
            """    wire [7:0] neg_d = conditional_neg(divisor, ~(sign & divisor[7]));
    wire top_d = (sign & divisor[7]) | (divisor[7] ^ (|divisor[6:0]));
    always @(posedge clk)""",
        ).replace(
            "NEG_DIVISOR <= conditional_neg(divisor, ~(sign & divisor[7]));",
            "NEG_DIVISOR <= {top_d, neg_d[6:0]};",
        )
    return v


def generate():
    rng = Random(423)
    for _ in range(520):
        k = tuple(
            rng.choice(ls)
            for ls in (
                [3, 4, 4, 5, 5, 6],
                [0, 2, 3],
                [0, 0, 1, 2, 3],
                [0, 0, 1, 2, 3, 4],
                [0, 1],
                range(32),
                range(4),
                [1, 2, 2, 2, 3],
            )
        )
        yield k, build(*k)
