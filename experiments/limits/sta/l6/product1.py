"""Factor shifts four and five through a product of selected data clauses."""

from random import Random
from run6 import parent

CASE = 1


def build(order, inv, neg, hold, edge, mode, odd, merge, alt):
    s = parent(1)
    s = s[: s.index("    wire [7:4] z;")]
    k = lambda i: "(* keep *) " if hold >> i & 1 else ""
    for i in [0, 3, 1, 2]:
        a = "~ctrl[0]" if i & 1 else "ctrl[0]"
        b = "~ctrl[1]" if i & 2 else "ctrl[1]"
        e = f"{a} | {b}"
        if i == 1 and edge & 1:
            e = "d0 | ctrl[1]"
        if i == 2 and edge & 2:
            e = "d0 | ctrl[0]"
        if inv >> i & 1:
            s += f"    {k(i)}wire n{i} = {e};\n    wire d{i} = ~n{i};\n"
        else:
            s += f"    {k(i)}wire d{i} = ~({e});\n    wire n{i} = ~d{i};\n"
    for i in range(4):
        terms = [f"(in[{j+i}] & d{j})" for j in order]
        s += f"    {k(4)}wire l{i} = ~({terms[0]} | {terms[1]});\n"
        s += f"    {k(5)}wire h{i} = ~(s | {terms[2]} | {terms[3]});\n"
    pair = [
        "ctrl[1] ? in[7] : in[5]",
        "(ctrl[1] & in[7]) | (~ctrl[1] & in[5])",
        "(ctrl[1] | in[5]) & (~ctrl[1] | in[7])",
    ][odd]
    s += f"    {k(6)}wire pair = {pair};\n"
    p = ["(n0 | in[4])", "(n2 | in[6])", "(~ctrl[0] | pair)"]
    if merge:
        s += f"    {k(7)}wire side = ctrl[0] ? in[7] : in[6];\n"
        p = ["(n0 | in[4])", "(n1 | in[5])", "(~ctrl[1] | side)"]
    # A product of clauses defaults to one. Force zero for indices beyond bit 7.
    forms = [
        " & ".join(p[mode:] + p[:mode]),
        "n3 & (ctrl[0] | pair) & (n1 | in[6])",
        "~ctrl[1] & (n0 | in[6]) & (n1 | in[7])",
        "(~n0 & in[7])",
    ]
    if merge and alt:
        forms[2] = "~ctrl[1] & side"
    if neg & 1:
        forms[1] = "(~ctrl[0] & pair) | (d1 & in[6])"
    if neg & 2:
        forms[2] = "(d0 & in[6]) | (d1 & in[7])"
    if neg & 4:
        forms[3] = "d0 & in[7]"
    for i, form in enumerate(forms):
        s += f"    wire z{i} = ~({form});\n"
        s += f"    assign out[{i+4}] = ~(s | z{i});\n    assign out[{i}] = ~((l{i} & h{i}) | (s & z{i}));\n"
    return s + "endmodule\n"


def generate():
    r = Random(612)
    for _ in range(587):
        k = tuple(
            r.choice(q)
            for q in (
                [(1, 2, 0, 3), (2, 1, 3, 0), (1, 2, 3, 0), (2, 1, 0, 3)],
                range(16),
                range(8),
                [32, 48, 64, 96, 112, 160, 224, 255, r.randrange(256)],
                [0, 0, 1, 2, 3],
                range(3),
                range(3),
                [0, 0, 0, 1],
                range(2),
            )
        )
        yield k, build(*k)
