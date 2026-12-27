from explore import sweep, product, GOLD
from itertools import permutations
import sys


def barrel(bits, first, polarity, last, merge, keep):
    i, j, k = bits
    mask = 1 << k
    pre = "(* keep *) " if keep & 1 else ""
    mid = "(* keep *) " if keep & 2 else ""
    v = f"""module barrel_shifter (in, ctrl, out);
    input [7:0] in;
    input [2:0] ctrl;
    output [7:0] out;
    {pre}wire [3:0] dec;
    {mid}wire [7:0] z;
"""
    for t in range(4):
        v += f"    assign dec[{t}] = {{ctrl[{j}],ctrl[{i}]}} == 2'd{t};\n"
    sel = f"ctrl[{k}]"
    data = "in"
    if first:
        v += f"    wire [7:0] shifted = {sel} ? (in >> {mask}) : in;\n"
        data = "shifted"
    for b in range(8):
        terms = []
        for t in range(4):
            x = b + ((t % 2) << i) + ((t // 2) << j)
            if x >= 8:
                if polarity:
                    terms.append(f"~dec[{t}]")
                continue
            d = f"dec[{t}]"
            terms.append(f"({d} & {data}[{x}])" if not polarity else f"(~{d} | {data}[{x}])")
        op = " | " if not polarity else " & "
        if merge and len(terms) == 4:
            terms = ["(" + op.join(terms[:2]) + ")", "(" + op.join(terms[2:]) + ")"]
        v += f"    assign z[{b}] = {op.join(terms)};\n"
    if first:
        v += "    assign out = z;\n"
    else:
        for b in range(8):
            a = f"z[{b}]"
            t = f"z[{b+mask}]" if b + mask < 8 else "1'b0"
            e = [
                f"{sel} ? {t} : {a}",
                f"({sel} & {t}) | (~{sel} & {a})",
                f"(~{sel} | {t}) & ({sel} | {a})",
            ][last]
            v += f"    assign out[{b}] = {e};\n"
    return v + "endmodule\n"


def rounding(widths, form, keep, mode=0):
    header = (GOLD / "case2/rtl.v").read_text().split("    localparam")[0]
    lo = [
        "dir | (r & (m2 | (near & (s | x[0]))))",
        "hi & (m1 | m2 | s | x[0])",
        "m1 ? direct : (r & (m2 | (~m0 & (s | x[0]))))",
        "m1 ? direct : (r & (m2 | (~m0 & (s | x[0]))))",
    ][form]
    high = [
        "dir | (r & (m2 | near))",
        "m1 ? direct : (r & (m2 | ~m0))",
        "m1 ? direct : (r & (m2 | ~m0))",
        "up",
    ][form]
    if form == 3:
        high = lo
    v = header + f"""    wire [DAT_WIDTH-1:0] x = abs_value_i;
    wire m0 = rnd_mode_i[0], m1 = rnd_mode_i[1], m2 = rnd_mode_i[2];
    wire r = round_sticky_bits_i[1], s = round_sticky_bits_i[0];
    wire near = ~m1 & ~m0;
    wire direct = (r | s) & (m0 ^ sign_i);
    wire dir = m1 & direct;
    wire hi = {high};
    wire up = {lo};
    wire [DAT_WIDTH-1:0] rounded;
    if (DAT_WIDTH == 24) begin : split
"""
    pos = 0
    for i, w in enumerate(widths):
        e = pos + w - 1
        ks = "(* keep *) " if keep & 1 else ""
        ka = "(* keep *) " if keep & 2 else ""
        if i:
            if mode == 0:
                enabled = "hi & " + " & ".join("g" + str(t) for t in range(i))
            elif mode == 1:
                enabled = f"hi & (&x[{pos-1}:0])"
            else:
                enabled = f"en{i-1} & g{i-1}" if i > 1 else "hi & g0"
            v += f"        {ks}wire en{i} = {enabled};\n"
        if e < 23 and mode != 1:
            v += f"        {ka}wire g{i} = &x[{e}:{pos}];\n"
        if i == 0 and form != 3:
            v += f"""        assign rounded[0] = up ^ x[0];
        assign rounded[{e}:1] = x[{e}:1] + (hi & x[0]);
"""
        else:
            v += f"        assign rounded[{e}:{pos}] = x[{e}:{pos}] + {('en'+str(i)) if i else 'up'};\n"
        pos += w
    assert pos == 24
    return v + """    end else begin : generic_width
        assign rounded = x + up;
    end
    assign abs_rounded_o = m2 & (m1 | m0) ? {DAT_WIDTH{1'bx}} : rounded;
    assign exact_zero_o = ~|{x, r, s};
    assign sign_o = (effective_subtraction_i & exact_zero_o) ? (rnd_mode_i == 3'b010) : sign_i;
endmodule
"""


if __name__ == "__main__":
    if "barrel" in sys.argv:
        sweep(
            1,
            "barrel",
            [
                ("".join(map(str, a[0] + a[1:])), barrel(*a))
                for a in product(
                    permutations(range(3)), range(2), range(2), range(3), range(2), range(4)
                )
                if not (a[1] and a[3])
            ],
        )
    if "round" in sys.argv:
        groups = [
            (8, 7, 5, 4),
            (10, 8, 6),
            (11, 7, 6),
            (12, 7, 5),
            (12, 12),
            (11, 13),
            (8, 8, 8),
            (9, 8, 7),
            (9, 9, 6),
            (10, 7, 7),
            (7, 7, 6, 4),
            (8, 6, 6, 4),
            (7, 6, 6, 5),
            (8, 7, 6, 3),
        ]
        sweep(
            2,
            "round",
            [
                ("_".join(map(str, a[0] + a[1:])), rounding(*a))
                for a in product(groups, range(4), [1, 3], [0, 1, 2])
                if a[3] != 1 or a[2] == 1
            ],
        )
