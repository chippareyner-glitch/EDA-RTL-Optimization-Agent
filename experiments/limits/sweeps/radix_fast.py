from radix import divider
from explore import product, sweep


def make(cnt, keep, inv, co, group, stage):
    v = divider(cnt, 2, keep, 1, inv, co)
    v = v.replace("        integer i;\n", "")
    v = v.replace("    wire [7:0] next_r = r ^ NEG_DIVISOR ^ carry[7:0];", "")
    start = v.index("    wire [7:0] next_r =")
    end = v.index("    always @", start)
    a = "(* keep *) " if group & 1 else ""
    b = "(* keep *) " if group & 2 else ""
    extra = f"""    wire [7:0] sub = r ^ NEG_DIVISOR ^ carry[7:0];
    {a}wire shift_sub = advance & CO;
    {a}wire shift_pass = advance & ~CO;
    {b}wire last_sub = finish & CO;
    {b}wire keep_r = hold | (finish & ~CO);
"""
    v = v[:start] + extra + v[end:]
    v = v.replace("(advance & CO)", "shift_sub")
    start = v.index("        SR[8] <=")
    end = v.index("    end\nendmodule", start)
    v = v[:start] + """        SR[8] <= (initiate & magnitude[7]) | (advance & SR[7]) |
                 (last_sub & sub[0]) | (keep_r & SR[8]);
        SR[15:9] <= ({7{shift_sub}} & sub[6:0]) | ({7{shift_pass}} & r[6:0]) |
                    ({7{last_sub}} & sub[7:1]) | ({7{keep_r}} & r[7:1]);
""" + v[end:]
    if stage:
        v = v.replace(
            "    wire [7:0] sub = r ^ NEG_DIVISOR ^ carry[7:0];",
            """    (* keep *) wire g45 = g[5] | (p[5] & g[4]);
    (* keep *) wire p45 = p[5] & p[4];
    wire c6 = g45 | (p45 & gl);
    wire c7 = g[6] | (p[6] & c6);
    wire [7:0] sub = r ^ NEG_DIVISOR ^ {c7, c6, carry[5:0]};""",
        )
    return v


if __name__ == "__main__":
    sweep(
        8,
        "radix_fast",
        [
            ("".join(map(str, a)), make(*a))
            for a in product(range(2), [2, 3, 7], range(2), range(2), [0, 1, 3], range(2))
        ],
    )
