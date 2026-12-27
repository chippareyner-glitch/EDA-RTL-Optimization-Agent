"""Mix shared selectors with the final shift; zero-fill happens at the boundaries."""

from itertools import product


def generate_one(bits, pol, mid, group, keep, last):
    a, b, c = bits
    d = 1 << c
    k = lambda n: "(* keep *) " if keep & n else ""
    v = """module barrel_shifter(input [7:0] in, input [2:0] ctrl, output [7:0] out);
"""
    v += f"    wire s = ctrl[{c}];\n    {k(1)}wire [3:0] dec;\n    {k(2)}wire [7:0] z;\n"
    for j in range(4):
        v += f"    assign dec[{j}] = {{ctrl[{b}],ctrl[{a}]}} == 2'd{j};\n"
    for i in reversed(range(8)):
        active = pol if i < d else mid
        terms = []
        for j in range(4):
            offset = (j % 2 << a) + (j // 2 << b)
            index = i + offset
            if index >= 8:
                if active:
                    terms.append(f"~dec[{j}]")
                continue
            control = f"dec[{j}]"
            if group == 1 and i < d:
                control = f"({control} & ~s)"
            if group == 2 and i >= d:
                control = f"({control} & s)"
            if group == 3 and i >= d:
                control = f"({control} & ~s)"
            terms.append(f"(~{control} | in[{index}])" if active else f"({control} & in[{index}])")
        z = (" & " if active else " | ").join(terms)
        if active and (group == 1 and i < d or group == 3 and i >= d):
            z = f"~s & ({z})"
        if active and group == 2 and i >= d:
            z = f"s & ({z})"
        v += f"    assign z[{i}] = {z};\n"
    for i in range(8):
        lo = f"z[{i}]"
        hi = f"z[{i + d}]" if i + d < 8 else "1'b0"
        if group == 1 and i < d:
            term = f"{lo} | (s & {hi})"
        else:
            term = [f"s ? {hi} : {lo}", f"(~s & {lo}) | (s & {hi})", f"(s | {lo}) & (~s | {hi})"][last]
        v += f"    assign out[{i}] = {term};\n"
    return v + "endmodule\n"


def generate(i):
    assert i == 1
    for b in [(0, 1, 2), (2, 1, 0), (0, 2, 1), (1, 0, 2)]:
        for p, q, g, k, t in product(range(2), range(2), range(2), [0, 2], [0, 1, 2]):
            if g and t:
                continue
            yield "sel" + "".join(map(str, (*b, p, q, g, k, t))), generate_one(b, p, q, g, k, t)
