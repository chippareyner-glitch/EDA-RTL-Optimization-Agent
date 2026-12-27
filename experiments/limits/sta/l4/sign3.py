"""Use the larger operand's original sign directly, including the equal-sign case."""

from balance3 import build as base
from random import Random

CASE = 3


def build(w, first, cut, cmp, keep, adjust, mode, zero):
    s = base(w, first, cut, 0, cmp, keep, adjust)
    s = s[: s.index("    wire nonzero =")]
    # When signs differ, equal magnitudes use the second sign. If the
    # wrapped magnitude is zero, only a same-sign subtraction keeps a sign.
    expr = [
        "greater ? sa : b[M]",
        "(greater & sa) | (~greater & b[M])",
        "(greater | b[M]) & (~greater | sa)",
    ][mode % 3]
    z = ["same | (|mag)", "|{same,mag}", "|{mag,same}", "~((~|mag) & ~same)"][zero]
    attr = "(* keep *) " if mode >= 3 else ""
    return s + f"""    // With equal signs either operand gives sa. A magnitude tie chooses b.
    {attr}wire sign_bit = {expr};
    wire keep_sign = {z};
    assign c = {{sign_bit & keep_sign, mag}};
endmodule
"""


def generate():
    rng = Random(301)
    for _ in range(365):
        w, first = rng.choice([(5, 1), (5, 1), (5, 1), (5, 3), (4, 3), (4, 3), (4, 2), (6, 1), (6, 2)])
        k = (
            w,
            first,
            rng.choice([12, 13, 14, 15, 15, 16, 16, 17]),
            rng.choice([0, 1, 1]),
            rng.choice([0, 1, 1, 3]),
            rng.choice([0, 1, 1, 2]),
            rng.randrange(6),
            rng.randrange(4),
        )
        yield k, build(*k)
