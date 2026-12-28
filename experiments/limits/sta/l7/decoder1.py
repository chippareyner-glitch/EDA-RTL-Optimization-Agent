"""Share high operands with the lower bank using a pair for any two adjacent shift amounts."""

from random import Random
from product1 import build as product

CASE = 1


def build(mate, part, high, ctrl, choice, edge, keep, layout, style):
    s = product([2, 1, 3, 0], 0, 7, 32, 0, 2, 1, 0, 0)
    s = s[: s.index("    wire d0 =")]

    def k(i):
        return "(* keep *) " if (keep >> i) & 1 else ""

    for j in [0, 3, 1, 2]:
        x = "ctrl[0]" if j & 1 else "~ctrl[0]"
        y = "ctrl[1]" if j & 2 else "~ctrl[1]"
        expr = f"{x} & {y}"
        if j in (1, 2):
            a, b = f"ctrl[{j-1}]", f"ctrl[{2-j}]"
            expr = [expr, f"~({b} | d0)", f"{a} & ~d3", f"~(~{a} | {b})"][(ctrl >> (2 * (j - 1))) & 3]
        s += f"    {k(j)}wire d{j} = {expr};\n"
    for i in range(4):
        p = 1 if layout >> i & 1 else 2
        q = 3 if not edge >> i & 1 else 0

        def term(t):
            return f"(in[{i+t}] & d{t})"

        s += f"    {k(4)}wire l{i} = ~({term(p)} | {term(3-p)});\n"
        s += f"    {k(5)}wire h{i} = ~(s | {term(q)} | {term(3-q)});\n"
    # Operand pair is a row or a column of the 2x2 table of ctrl[1:0].
    lo, hi, c, v = [
        (1, 3, "ctrl[1]", "ctrl[0]"),
        (0, 2, "ctrl[1]", "~ctrl[0]"),
        (2, 3, "ctrl[0]", "ctrl[1]"),
        (0, 1, "ctrl[0]", "~ctrl[1]"),
    ][mate]
    side = f"in[{lo+4}]"
    other = f"in[{hi+4}]"
    expr = [
        f"{c} ? {other} : {side}",
        f"({c} & {other}) | (~{c} & {side})",
        f"({c} | {side}) & (~{c} | {other})",
    ][style]
    s += f"    {k(6)}wire pair = {expr};\n"
    terms = [(f"d{j}", f"in[{j+4}]") for j in range(4) if j not in (lo, hi)] + [(v, "pair")]
    terms = terms[part:] + terms[:part]
    pos = " & ".join(f"(~({a}) | {b})" for a, b in terms)
    sop = " | ".join(f"({a} & {b})" for a, b in terms)
    forms = [
        sop if high else pos,
        "(d0 & in[5]) | (d1 & in[6]) | (d2 & in[7])",
        "(d0 & in[6]) | (d1 & in[7])",
        "d0 & in[7]",
    ]
    if mate == 0:
        forms[1] = ["(~ctrl[0] & pair) | (d1 & in[6])", "~d3 & (ctrl[0] | pair) & (~d1 | in[6])"][
            choice & 1
        ]
    if mate == 2:
        forms[2] = "~ctrl[1] & pair"
    if choice & 2:
        forms[2] = "(d1 & in[7]) | (d0 & in[6])"
    for i, f in enumerate(forms):
        s += f"    {k(7+i)}wire z{i} = ~({f});\n"
        s += f"    assign out[{i+4}] = ~(s | z{i});\n    assign out[{i}] = ~((l{i} & h{i}) | (s & z{i}));\n"
    return s + "endmodule\n"


def generate():
    r = Random(711)
    for _ in range(604):
        k = tuple(
            r.choice(q)
            for q in (
                [0, 0, 0, 0, 1, 2, 3],
                range(3),
                range(2),
                [0, 0, 0, 5, 15, r.randrange(16)],
                range(4),
                range(16),
                [0, 32, 32, 48, 96, 96, 112, 224, 352, 480, r.randrange(2048)],
                range(16),
                range(3),
            )
        )
        yield k, build(*k)
