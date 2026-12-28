"""Choose mux or masked writes and the storage polarity independently across slots."""

from random import Random
from slots6 import build as slot

CASE = 6


def build(polar, inv, mode, keep, ctrl, mid, flag, flip, gate, code):
    s = slot(5, ctrl, mid, flag, flip, 0, 0, 2, gate, 0, 3, code)
    decl = "    reg [3:0] inverted, slot1, slot2, slot3;"
    regs = ["inverted"] + [f"inv{i}" if polar >> i - 1 & 1 else f"slot{i}" for i in range(1, 4)]
    lines = "    reg [3:0] " + ", ".join(regs) + ";\n"
    for i in range(1, 4):
        if regs[i] == f"slot{i}":
            continue
        lines += f"    wire [3:0] slot{i} = ~{regs[i]};\n"
        terms = f"({{4{{w{i}}}}} & dataIn) | ({{4{{~w{i}}}}} & slot{i})"
        e = [
            f"~({terms})",
            f"~(w{i} ? dataIn : slot{i})",
            f"w{i} ? ~dataIn : inv{i}",
            f"({{4{{w{i}}}}} & ~dataIn) | ({{4{{~w{i}}}}} & inv{i})",
        ][mode]
        s = s.replace(f"slot{i} <= w{i} ? dataIn : slot{i};", f"inv{i} <= {e};")
        if keep >> i - 1 & 1:
            s = s.replace(f"wire w{i} =", f"(* keep *) wire w{i} =")
    s = s.replace(decl + "\n", lines)
    if inv:
        s = s.replace("levels = state;", f"levels = state ^ 3'd{inv};")
        s = s.replace(
            "state <= {3{~Rst}} & {hi,middle,lo};",
            "state <= ({3{~Rst}} & {hi,middle,lo}) ^ 3'd" + str(inv) + ";",
        )
    return s


def generate():
    r = Random(766)
    for inv in range(8):
        for polar in range(1, 8):
            for mode in range(4):
                k = (polar, inv, mode, 0, 0, 2, 2, 0, 0, 0)
                yield k, build(*k)
    for _ in range(302):
        k = tuple(
            r.choice(q)
            for q in (
                [1, 2, 3, 3, 5, 6, 7],
                [0, 0, 0, 2, 4, 6],
                range(4),
                range(8),
                [0, 0, 0, 1],
                [1, 2, 2],
                [2, 2, 3],
                [0, 0, 4, 6],
                [0, 0, 0, 3],
                [0, 0, 0, 4, 8],
            )
        )
        yield k, build(*k)
