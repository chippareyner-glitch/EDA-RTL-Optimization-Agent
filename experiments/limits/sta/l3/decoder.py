"""Split the slow mixed-polarity minterms from the two uniform-polarity ones."""

from itertools import product
from random import Random

CASE = 1


def build(rev, first, shape, keep, high, sel, flip, mask):
    attr = lambda i: "(* keep *) " if i & keep else ""
    a, b = ("ctrl[0]", "ctrl[1]") if not rev else ("ctrl[1]", "ctrl[0]")
    order = [(1, 2, 0, 3), (0, 3, 1, 2), (0, 3, 2, 1), (2, 1, 3, 0)][first]

    def idx(j):
        return j if not rev else (j >> 1) + 2 * (j & 1)

    s = """module barrel_shifter(input [7:0] in, input [2:0] ctrl, output [7:0] out);
    wire s = ctrl[2];
    wire [7:0] z;
"""
    for j in range(4):
        n = idx(j)
        dec = [f"{{{b},{a}}} == 2'd{j}", f"{'' if j&1 else '~'}{a} & {'' if j&2 else '~'}{b}"][flip]
        s += f"    {attr(1 if n in (0,3) else 2)}wire d{n} = {dec};\n"
    for i in range(8):
        inv = mask >> max(0, i - 3) & 1

        def term(j):
            value = f"in[{i+j}]" if i + j <= 7 else "1'b0"
            return f"(~d{j} | {value})" if inv else f"(d{j} & {value})"

        def make_pair(lo):
            return (" & " if inv else " | ").join(term(j) for j in order[lo : lo + 2])

        if i < 4:
            x, y = make_pair(0), make_pair(2)
            if shape in (1, 2):
                s += f"    {attr(4)}wire pair{i} = {x};\n"
                x = f"pair{i}"
            if shape == 2:
                s += f"    {attr(8)}wire rest{i} = {y};\n"
                y = f"rest{i}"
            op = " & " if inv else " | "
            z = x + op + (y if shape == 0 else "(" + y + ")")
        elif i <= 5 and high >> (i - 4) & 1:

            def val(j):
                return f"in[{i+idx(j)}]" if i + idx(j) <= 7 else "1'b0"

            z = f"{a} ? ({b} ? {val(3)} : {val(1)}) : ({b} ? {val(2)} : {val(0)})"
        else:
            z = (" & " if inv else " | ").join(term(j) for j in order if i + j < 8 or inv)
        s += f"    assign z[{i}] = {z};\n"
    for i in range(4):
        eq = [
            f"s ? z[{i+4}] : z[{i}]",
            f"(~s & z[{i}]) | (s & z[{i+4}])",
            f"(s | z[{i}]) & (~s | z[{i+4}])",
        ][sel]
        s += f"    assign out[{i}] = {eq};\n"
    s += "    assign out[7:4] = z[7:4] & {4{~s}};\nendmodule\n"
    return s


def generate():
    pool = list(
        product(
            [0, 1],
            range(4),
            range(3),
            [0, 1, 2, 3, 5, 9, 12, 13],
            range(4),
            [0, 1, 2],
            [0, 1],
            [0, 16, 24, 16, 16, 30, 1, 31],
        )
    )
    for k in Random(781).sample(pool, 680):
        yield k, build(*k)
