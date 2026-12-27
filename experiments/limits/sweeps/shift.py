"""Two bits of predecode and shared upper/lower matches for the final shift."""

from explore import sweep, product
from itertools import permutations


def shift(order, lower, upper, control, tail):
    v = """module barrel_shifter(in, ctrl, out);
    input [7:0] in;
    input [2:0] ctrl;
    output [7:0] out;
    wire [3:0] d;
    wire [7:0] z;
"""
    for j in order:
        v += f"    assign d[{j}] = ctrl[1:0] == 2'd{j};\n"
    for b in range(8):
        parts = []
        polarity = lower if b < 4 else upper if b == 4 else tail
        for j in order:
            if b + j >= 8:
                if polarity:
                    parts.append(f"~d[{j}]")
                continue
            d = f"d[{j}]"
            if b < 4 and control in (3, 4):
                d = f"({d} & ~ctrl[2])"
            if polarity:
                parts.append(f"(~{d} | in[{b+j}])")
            else:
                parts.append(f"({d} & in[{b+j}])")
        op = " & " if polarity else " | "
        data = op.join(parts)
        if b < 4 and control in (3, 4) and polarity:
            data = f"(~ctrl[2] & ({data}))"
        v += f"    assign z[{b}] = {data};\n"
    v += "    assign out[7:4] = z[7:4] & {4{~ctrl[2]}};\n"
    term = [
        "ctrl[2] ? z[7:4] : z[3:0]",
        "(z[7:4] & {4{ctrl[2]}}) | (z[3:0] & {4{~ctrl[2]}})",
        "(z[7:4] | {4{~ctrl[2]}}) & (z[3:0] | {4{ctrl[2]}})",
        "(z[7:4] & {4{ctrl[2]}}) | z[3:0]",
        "(z[7:4] & {4{ctrl[2]}}) | z[3:0]",
    ][control]
    return v + f"    assign out[3:0] = {term};\nendmodule\n"


if __name__ == "__main__":
    sweep(
        1,
        "shift",
        [
            ("".join(map(str, a[0] + a[1:])), shift(*a))
            for a in product(list(permutations(range(4)))[::2], range(2), range(2), range(4), range(2))
        ],
    )
