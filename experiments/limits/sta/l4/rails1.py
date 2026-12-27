"""Factor a common two-input mux at the barrel boundary and vary minterm timing."""

from random import Random
from itertools import permutations

CASE = 1


def build(order, rev, mid, top, hold, mixed, lo, inv):
    k = lambda m: "(* keep *) " if hold & m else ""
    s = f"""module barrel_shifter(input [7:0] in, input [2:0] ctrl, output [7:0] out);
    wire s = ctrl[2];
    wire [7:{4 if mixed==2 else 0}] z;
"""
    for i in ([0, 2, 1, 3] if rev else [0, 1, 2, 3]):
        expr = f"{'' if i&1 else '~'}ctrl[0] & {'' if i&2 else '~'}ctrl[1]"
        if inv >> i & 1:
            s += f"    {k(1)}wire n{i} = ~({expr});\n    wire d{i} = ~n{i};\n"
        else:
            s += f"    {k(1)}wire d{i} = {expr};\n"
    for i in range(4):
        terms = [f"(d{j} & in[{i+j}])" for j in order]
        a, b = " | ".join(terms[:2]), " | ".join(terms[2:])
        if mixed:
            s += f"    {k(2)}wire na{i} = ~({a});\n"
            s += f"    {k(4)}wire nb{i} = ~({b}{' | s' if mixed==2 else ''});\n"
            if mixed != 2:
                s += f"    assign z[{i}] = ~(na{i} & nb{i});\n"
        else:
            s += f"    assign z[{i}] = {a} | {b};\n"
    s += f"    {k(8)}wire odd_pair = ctrl[1] ? in[7] : in[5];\n"
    if mid >= 2:
        s += f"    {k(16)}wire even_pair = ctrl[1] ? in[6] : in[4];\n"
    e = [
        "(ctrl[0] & odd_pair) | (d0 & in[4]) | (d2 & in[6])",
        "(d0 & in[4]) | (d2 & in[6]) | (ctrl[0] & odd_pair)",
        "(ctrl[0] & odd_pair) | (~ctrl[0] & even_pair)",
        "ctrl[0] ? odd_pair : even_pair",
        "(ctrl[0] | even_pair) & (~ctrl[0] | odd_pair)",
    ][mid]
    s += f"    assign z[4] = {e};\n"
    s += "    assign z[5] = (~ctrl[0] & odd_pair) | (d1 & in[6]);\n"
    s += "    assign z[6] = (d1 & in[7]) | (d0 & in[6]);\n"
    s += (
        "    assign z[7] = "
        + ["d0 & in[7]", "~(d1 | d2 | d3) & in[7]", "(~d1 & ~d2 & ~d3) & (~d0 | in[7])"][top]
        + ";\n"
    )
    for i in range(4):
        e = [
            f"s ? z[{i+4}] : z[{i}]",
            f"(s & z[{i+4}]) | (~s & z[{i}])",
            f"(~s | z[{i+4}]) & (s | z[{i}])",
        ][lo]
        if mixed == 2:
            e = f"~((na{i} & nb{i}) | (s & ~z[{i+4}]))"
        s += f"    assign out[{i}] = {e};\n"
    return s + "    assign out[7:4] = z[7:4] & {4{~s}};\nendmodule\n"


def generate():
    rng = Random(315)
    for _ in range(535):
        k = (
            rng.choice(
                [
                    (1, 2, 0, 3),
                    (0, 3, 1, 2),
                    (2, 1, 3, 0),
                    (3, 0, 1, 2),
                    rng.choice(list(permutations(range(4)))),
                ]
            ),
            rng.randrange(2),
            rng.randrange(5),
            rng.randrange(3),
            rng.randrange(32),
            rng.randrange(3),
            rng.randrange(3),
            rng.choice([0, 0, 6, 9, 15, rng.randrange(16)]),
        )
        yield k, build(*k)
