"""A disabled read port makes unused storage writable even on pop cycles."""

from random import Random
from slot6 import build as pointer
from level6 import build as levels

CASE = 6


def build(thermo, inv, zero, second, third, tail, keep, mode, wr, ctrl):
    if thermo:
        v = levels(inv, 0, 0, 0, 0, ctrl, 0, 0, 1, 0)
        e1, e2 = "~levels[1]", "~levels[2]"
    else:
        v = pointer(inv, 0, 1, 0, 0, 0, 0, 0, 0)
        e1, e2 = "~ptr[1]", "(~ptr[1] | ptr[0])"
    a = v.index("    wire write_en")
    b = v.index("    wire [3:0] word")
    v = v[:a] + v[b:]
    a = v.index("    wire write0")
    b = v.index("        if (EN) begin", a)
    defs = """    // On an enabled cycle the old read port is discarded. Slots at
    // or above the old depth are free. A pop reads the slot just below it.
"""
    if wr:
        q = ["", "EN & ~RW", "EN & ~Rst", "EN & ~RW & ~Rst"][wr]
        defs += f"    wire wr = {q};\n"
    req = "wr" if wr else "EN"
    es = [
        e1 if not second else "select_slot[1]",
        [e2, "select_slot[2]", "(ptr[0] & ptr[1])" if not thermo else "~levels[2]"][third],
        ["~FULL", "~full_now", "select_slot[3]"][tail],
    ]
    for i, e in enumerate(es, 1):
        k = "(* keep *) " if keep >> i & 1 else ""
        defs += f"    {k}wire w{i} = {req} & {e};\n"
    if zero in (0, 1, 2, 3):
        e = [
            "EN & (Rst | EMPTY)",
            "(EN & Rst) | (EN & EMPTY)",
            "EN & (Rst | (~RW & EMPTY))",
            "(EN & Rst) | (EN & ~Rst & EMPTY)",
        ][zero]
        k = "(* keep *) " if keep & 1 else ""
        defs += f"    {k}wire w0 = {e};\n"
        word = "w0 ? ({4{~Rst}} & dataIn) : slot0"
    else:
        e = ["~EN | (~Rst & ~EMPTY)", "~(EN & (Rst | EMPTY))", "~((EN & Rst) | (EN & EMPTY))"][
            zero - 4
        ]
        k = "(* keep *) " if keep & 1 else ""
        defs += f"    {k}wire keep0 = {e};\n"
        word = "({4{EN & ~Rst & EMPTY}} & dataIn) | ({4{keep0}} & slot0)"
    body = f"    always @(posedge clk) begin\n        slot0 <= {word};\n"
    for i in range(1, 4):
        rhs = [
            f"w{i} ? dataIn : slot{i}",
            f"~w{i} ? slot{i} : dataIn",
            f"({{4{{w{i}}}}} & dataIn) | ({{4{{~w{i}}}}} & slot{i})",
        ][mode]
        body += f"        slot{i} <= {rhs};\n"
    return (v[:a] + defs + body + v[b:]).replace("read_valid <= pop;\n\n", "read_valid <= pop;\n")


def generate():
    rng = Random(601)
    for t in [0, 1]:
        for inv in range(4 + 4 * t):
            for zero in range(7):
                for hold in [0, 15]:
                    k = (t, inv, zero, 0, 0, 0, hold, 0, 0, 0)
                    yield k, build(*k)
    for _ in range(425):
        t = rng.choice([0, 0, 1])
        k = (t,) + tuple(
            rng.choice(ns)
            for ns in (
                range(4 + 4 * t),
                range(7),
                [0, 0, 0, 1],
                [0, 0, 1, 2],
                [0, 0, 0, 0, 1, 2],
                range(16),
                range(3),
                [0, 0, 0, 0, 1, 2, 3],
                range(3),
            )
        )
        yield k, build(*k)
