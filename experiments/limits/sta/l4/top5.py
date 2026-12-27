"""Take the two-bit high carry out of the last increment, with both carry polarities."""

from gray5 import build as gray
from random import Random

CASE = 5


def build(cut, mix, guard, early, inv, swap, mode, gray_code):
    s = gray(cut, mix, 13, guard, 0, early, inv, swap, gray_code)
    e = [
        "gen_hi | (pass_hi & c[%d])" % cut,
        "(gen_hi | pass_hi) & (gen_hi | c[%d])" % cut,
        "pass_hi ? (c[%d] | gen_hi) : gen_hi" % cut,
    ][mode % 3]
    if mode >= 3:
        s = s.replace(
            "wire co = gen_hi | (pass_hi & c[%d]);" % cut,
            f"(* keep *) wire no_carry = ~({e});\n    wire co = ~no_carry;",
        )
    else:
        s = s.replace("wire co = gen_hi | (pass_hi & c[%d]);" % cut, f"wire co = {e};")
    return s


def generate():
    r = Random(912)
    for _ in range(415):
        k = tuple(
            r.choice(opts)
            for opts in (
                [5, 6, 6],
                [0, 1, 2, 2, 2, 3],
                [0, 2, 4, 6, 6],
                [2, 2, 3],
                range(2),
                [0, 2, 2, 3],
                range(6),
                [1, 2, 3, 3, 3],
            )
        )
        yield k, build(*k)
