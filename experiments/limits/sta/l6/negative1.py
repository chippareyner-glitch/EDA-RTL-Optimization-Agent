"""Keep the upper decode in negative polarity for both adjacent output banks."""

from random import Random
from run6 import parent

CASE = 1


def build(d1, d2, low, flip, same, mask, z4, sel, high):
    v = parent(CASE)
    k = lambda i: "(* keep *) " if mask >> i & 1 else ""
    a = v.index("    wire [7:4] z;")
    b = v.index("    wire na0")
    s = v[:a] + """    wire [7:4] nz;
    wire d0 = ~ctrl[0] & ~ctrl[1];
    wire d3 = ctrl[0] & ctrl[1];
"""
    for j, t in [(1, d1), (2, d2)]:
        c = f"ctrl[{j-1}]"
        other = f"ctrl[{2-j}]"
        e = [f"{c} & ~{other}", f"~(d0 | {other})", f"{c} & ~d3", f"~(~{c} | {other})"][t]
        s += f"    {k(j-1)}wire d{j} = {e};\n"
    for i in range(4):
        for j, pair in enumerate([(1, 2), (0, 3)]):
            if flip >> j & 1:
                pair = pair[::-1]
            terms = [f"(d{l} & in[{l+i}])" for l in pair]
            if j == 1:
                terms.insert(low, "s")
            term = " | ".join(terms)
            s += f"    {k(2+j)}wire n{'ab'[j]}{i} = ~({term});\n"
    for j in range(2):
        if not j and z4 == 4:
            continue
        x, y = f"in[{4+j}]", f"in[{6+j}]"
        c = "ctrl[1]"
        e = [f"{c} ? {y} : {x}", f"({c} & {y}) | (~{c} & {x})", f"({c} | {x}) & (~{c} | {y})"][same]
        if high >> j & 1:
            s += f"    {k(j+4)}wire inv{j} = ~({e});\n    wire u{j} = ~inv{j};\n"
        else:
            s += f"    {k(j+4)}wire u{j} = {e};\n"
    x, y = [
        ("~ctrl[0]", "ctrl[0]"),
        ("(d0 | d2)", "ctrl[0]"),
        ("~ctrl[0]", "(d1 | d3)"),
        ("(d0 | d2)", "(d1 | d3)"),
    ][sel]
    e = [
        f"~(({x} & u0) | ({y} & u1))",
        f"~(({y} & u1) | ({x} & u0))",
        f"(~u0 | {y}) & (~u1 | {x})",
        f"~((u0 | {y}) & (u1 | {x}))",
        f"~((d0 & in[4]) | (d2 & in[6]) | ({y} & u1))",
    ][z4]
    s += f"""    {k(6)}wire n4 = {e};
    assign nz[4] = n4;
    assign nz[5] = ~((~ctrl[0] & u1) | (d1 & in[6]));
    assign nz[6] = ~((d1 & in[7]) | (d0 & in[6]));
    assign nz[7] = ~(d0 & in[7]);
"""
    for i in range(4):
        s += f"    assign out[{i}] = ~((na{i} & nb{i}) | (s & nz[{4+i}]));\n"
    return s + """    assign out[7:4] = ~(nz | {4{s}});
endmodule
"""


def generate():
    r = Random(617)
    for _ in range(640):
        k = tuple(
            r.choice(q)
            for q in (
                [0, 0, 1, 2, 3],
                [0, 0, 1, 2, 3],
                range(3),
                range(4),
                [0, 0, 0, 1, 2],
                [8, 8, 12, 24, 40, 56, 72, 76, 120, 124, 127, r.randrange(128)],
                range(5),
                range(4),
                range(4),
            )
        )
        yield k, build(*k)
