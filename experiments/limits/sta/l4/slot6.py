"""Separate clear and write conditions for the only slot visible after reset."""

from random import Random
from bank6 import build as bank

CASE = 6


def build(inv, wr, full, ff, hold, mux, form, style, reverse):
    s = bank(1, inv, wr, full, ff, 1, hold & 3, mux)
    a = s.index("    always @(posedge clk)")
    b = s.index("\n", s.index("slot0 <=", a))
    k = lambda j: "(* keep *) " if hold & j else ""
    keep0 = [
        "~EN | (~Rst & (RW | ~EMPTY))",
        "~((EN & Rst) | write0)",
        "~EN | (~Rst & ~(~RW & EMPTY))",
        "~((EN & Rst) | (EN & ~RW & EMPTY))",
    ][form]
    wr0 = "write_en & EMPTY" if not reverse else "EN & ~Rst & (~RW & EMPTY)"
    rhs = [
        "({4{write0}} & dataIn) | ({4{keep0}} & slot0)",
        "({4{~write0}} | dataIn) & ({4{~keep0}} | slot0)",
        "write0 ? dataIn : (slot0 & {4{keep0}})",
        "keep0 ? slot0 : (dataIn & {4{write0}})",
    ][style]
    if style == 1:
        # Both masks are false during reset. The product form requires
        # an additional term to force the register low in this case.
        rhs += " & {4{~(EN & Rst)}}"
    return s[:a] + f"""    {k(4)}wire write0 = {wr0};
    {k(8)}wire keep0 = {keep0};
    always @(posedge clk) begin
        slot0 <= {rhs};""" + s[b:]


def generate():
    r = Random(666)
    for _ in range(396):
        k = tuple(
            r.choice(ls)
            for ls in (
                [0, 0, 1, 3, 3],
                [0, 1, 2, 2],
                [0, 1, 1, 2],
                [0, 1],
                range(16),
                [0, 0, 1, 2],
                range(4),
                [0, 0, 0, 1, 2, 3],
                [0, 1],
            )
        )
        yield k, build(*k)
