"""An idle post-division remainder is already reduced, so CO is zero even while stalled."""

from random import Random
from tail8 import build as base

CASE = 8


def build(cut, split, hold, style, msb, op, mask, flip, guard, sel):
    s = base(cut, split, hold, msb, 2, 2, style, 2, 0)
    a = s.index("    // When idle")
    b = s.index("    wire [7:0] neg_d =" if msb & 2 else "    always @(posedge clk)", a)
    k = lambda i: "(* keep *) " if mask >> i & 1 else ""
    expr = [
        "r ^ ({8{CO}} & delta)",
        "CO ? sub : r",
        "({8{CO}} & sub) | ({8{~CO}} & r)",
        "(r | {8{CO}}) & (sub | {8{~CO}})",
    ][op]
    sub = f"    {k(1)}wire [7:0] sub = r ^ delta;\n" if op else ""
    s = s[:a] + f"""    // At rest r is zero or a completed remainder below the divisor.
    // A zero divisor never generates a carry. This also covers backpressure.
    {k(0)}wire stay = hold | finish;
{sub}    {k(2)}wire [7:0] next_r = {expr};
""" + s[b:]
    if flip:
        s = s.replace(
            "wire CO = gh | (ph & gl);",
            f"wire no_carry = ~(gh | (ph & gl));\n    {k(3)}wire CO = ~no_carry;",
        )
    elif mask & 8:
        s = s.replace("wire CO = gh", "(* keep *) wire CO = gh")
    if guard:
        # CO is low at rest, but must still be ignored while loading and resetting.
        s = s.replace("(last & CO & ~rst)", "(finish & CO)")
        if guard & 1:
            s = s.replace("(advance & CO)", "(~rst & ~last & CO)")
        if guard & 2:
            s = s.replace("hold_q = hold | finish", "hold_q = ~rst & ~(initiate | advance)")
    if sel:
        s = s.replace(
            "wire stay = hold | finish;",
            [
                "",
                "wire stay = ~rst & ~(initiate | advance);",
                "wire stay = ~rst & (last | (~start_cnt & ~load));",
            ][sel],
        )
    return s


def generate():
    r = Random(865)
    for cut in [3, 4, 5]:
        for split in [2, 3, 4, 5, 6]:
            for op in (0, 1, 2):
                for m in (1, 9):
                    k = (cut, split, 11, 0, 1, op, m, 0, 0, 0)
                    yield k, build(*k)
    for _ in range(376):
        k = tuple(
            r.choice(q)
            for q in (
                [3, 3, 4, 4, 5],
                range(1, 7),
                [1, 3, 8, 9, 11, 11],
                range(2),
                [0, 1, 1, 1, 2, 3],
                range(4),
                range(16),
                range(2),
                range(4),
                [0, 0, 1, 2],
            )
        )
        yield k, build(*k)
