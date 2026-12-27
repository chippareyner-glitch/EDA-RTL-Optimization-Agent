"""Align the comparator and second-level zero detector with carry-skip boundaries."""

from random import Random
from sign3 import build as sign

CASE = 3


def build(w, first, cut, cmp, hold, adjust, mode, zero, late, alt):
    s = sign(w, first, cut, cmp, hold, adjust, mode, zero)
    if alt:
        # Only opposite signs consult the comparison. Then p equals x.
        s = s.replace("(|(p >> CUT))", "(|(x >> CUT))")
        if alt == 2:
            s = s.replace("= p[i] ? ~B[i] : gt[i]", "= x[i] ? ~B[i] : gt[i]")
            s = s.replace("= p[i] ? A[i] : gt[i]", "= x[i] ? A[i] : gt[i]")
    if late:
        a = s.index("    wire keep_sign")
        b = s.index("    assign c =", a)
        expr = [
            "same | lower | (|(mag >> LATE))",
            "|{same,lower,mag >> LATE}",
            "|{mag >> LATE,lower,same}",
            "(|(mag >> LATE)) | (same | lower)",
        ][zero]
        s = s[:a] + f"""    localparam LATE = M>{late} ? M-{late} : 1;
    (* keep *) wire lower = |(mag << (M-LATE));
    wire keep_sign = {expr};
""" + s[b:]
    return s


def generate():
    rng = Random(313)
    for _ in range(331):
        k = tuple(
            rng.choice(opts)
            for opts in (
                [4, 4, 4, 4, 5],
                [2, 3, 3, 3, 3],
                range(12, 19),
                [0, 1, 1],
                [1, 3, 3, 3],
                [0, 1, 2],
                range(6),
                range(4),
                [0, 0, 0, 3, 4, 5, 7, 8, 10, 12, 14, 16],
                [0, 0, 1, 2],
            )
        )
        yield k, build(*k)
