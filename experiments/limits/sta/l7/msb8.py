"""Exploit the guaranteed final carry on a selected subtraction."""

from random import Random
from negate8 import build as negate

CASE = 8


def build(form, split, cut, hold, early, mask, style, lower):
    s = negate(0, split, cut, style, mask)
    a = s.index("    wire [7:0] next_r")
    b = s.index("    always @(posedge clk)", a)
    tag = lambda i: "(* keep *) " if hold >> i & 1 else ""
    expr = [
        "r[7] & NEG_DIVISOR[7] & carry[7]",
        "g[7] & carry[7]",
        "carry[7] & (NEG_DIVISOR[7] & r[7])",
        "r[7] & (NEG_DIVISOR[7] & carry[7])",
    ][early]
    top = [
        "use_sub ? taken_msb : r[7]",
        "(use_sub & taken_msb) | (~use_sub & r[7])",
        "taken_msb | (~use_sub & r[7])",
        "r[7] & (~use_sub | (NEG_DIVISOR[7] & carry[7]))",
        "r[7] & ~(use_sub & delta[7])",
    ][form]
    lo = [
        "({7{use_sub}} & sub[6:0]) | ({7{~use_sub}} & r[6:0])",
        "r[6:0] ^ ({7{use_sub}} & delta[6:0])",
        "use_sub ? sub[6:0] : r[6:0]",
    ][lower]
    txt = """    // A selected difference carries out. Of the three MSB operands
    // at least two are set, so the sum bit equals their conjunction.
    wire [7:0] next_r;
"""
    if form < 3:
        txt += f"    {tag(0)}wire taken_msb = {expr};\n"
    txt += f"""    {tag(1)}wire final_bit = {top};
    assign next_r[7] = final_bit;
    assign next_r[6:0] = {lo};
"""
    s = s[:a] + txt + s[b:]
    if hold & 4:
        s = s.replace("    wire use_sub =", "    (* keep *) wire use_sub =")
    return s


def generate():
    r = Random(788)
    for _ in range(390):
        k = tuple(
            r.choice(ns)
            for ns in (
                range(5),
                [2, 3, 3, 3, 4, 5],
                [2, 3, 3, 3, 4, 5],
                range(8),
                range(4),
                [0, 0, 2, 2, 2, 3, 4, 6],
                [0, 1, 1, 1, 2],
                [0, 0, 0, 1, 2],
            )
        )
        yield k, build(*k)
