"""Predict zero on a suffix by assuming the lower sum is zero.

If sum[i]==0 in addition, carry[i]==A[i]^B[i]. In that case the carry out
equals A[i]|B[i]. Testing all predicted bits with the true lower bits is exact.
"""

from random import Random
from window3 import build as window

CASE = 3


def build(w, start, cut, hold, adj, mode, alt, n, mask, style, keep):
    s = window(w, start, cut, 1, hold, adj, mode, 1, 0, alt)
    j = s.index("    wire keep_sign")
    k = lambda t: "(* keep *) " if keep >> t & 1 else ""
    terms = ["(A | B)", "(x | B)", "(x | A)", "(p | B)"][style]
    src = ["x", "p"][mask & 1]
    body = f"""    // For opposite signs, a zero sum bit forces the next carry to A | B.
    // Compare high bits against that prediction while the lower sum settles.
    localparam LATE = M>{n} ? M-{n} : 1;
    {k(0)}wire [M-1:0] predicted = ({terms} << 1);
    {k(1)}wire [M-1:0] different = {src} ^ predicted;
    {k(2)}wire nonzero_low = |(mag << (M-LATE));
    {k(3)}wire nonzero_high = |(different >> LATE);
"""
    expr = [
        "same | nonzero_low | nonzero_high",
        "nonzero_low | (same | nonzero_high)",
        "(same | nonzero_low) | nonzero_high",
        "|{same,nonzero_low,nonzero_high}",
    ][mask >> 1]
    return s[:j] + body + f"    wire keep_sign = {expr};\n" + s[s.index("    assign c =", j) :]


def generate():
    rng = Random(733)
    for n in range(1, 14):
        for style in range(4):
            for keep in [0, 12]:
                k = (4, 3, 14, 3, 0, 1, 0, n, 0, style, keep)
                yield k, build(*k)
    for _ in range(328):
        k = tuple(
            rng.choice(q)
            for q in (
                [4, 4, 4, 5],
                [2, 3, 3],
                [13, 14, 14, 15, 16, 17],
                [1, 3, 3],
                [0, 1, 2],
                range(6),
                [0, 0, 1, 2],
                range(2, 12),
                range(8),
                range(4),
                range(16),
            )
        )
        yield k, build(*k)
