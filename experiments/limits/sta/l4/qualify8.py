"""Keep subtract selection separate from shift and idle enables."""

from fold8 import build as fold
from packed8 import build as packed
from random import Random

CASE = 8


def build(cut, flag, mode, msb, ctr, guard, ctrl, form, keep):
    if ctr:
        s = packed(cut, flag, mode, 1, 8, msb, ctr - 1, 3, 0)
    else:
        s = fold(cut, flag, 0, mode, 1, 9, msb, 2)
    use = [
        "start_cnt",
        "~hold",
        "(advance | finish)",
        "(shifting | last)" if ctr else "(|cnt)",
        "(~rst & start_cnt)",
    ][guard]
    stay = ["hold | finish", "~(advance | initiate | rst)", "~rst & (last | (~start_cnt & ~load))"][
        ctrl
    ]
    s = s.replace("wire use_sub = start_cnt & CO;", f"wire use_sub = {use} & CO;")
    s = s.replace("wire stay = hold | finish;", f"wire stay = {stay};")
    s = s.replace(
        "wire [7:0] sub = r ^ (NEG_DIVISOR ^ carry[7:0]);",
        "wire [7:0] sub = "
        + ["r ^ (NEG_DIVISOR ^ carry[7:0])", "p ^ carry[7:0]", "(r ^ carry[7:0]) ^ NEG_DIVISOR"][form]
        + ";",
    )
    if keep & 1:
        s = s.replace("wire use_sub =", "(* keep *) wire use_sub =")
    if keep & 2:
        s = s.replace("wire [7:0] next_r =", "(* keep *) wire [7:0] next_r =")
    return s


def generate():
    r = Random(821)
    for _ in range(430):
        k = tuple(
            r.choice(opts)
            for opts in (
                [3, 4, 4, 4, 5],
                [0, 0, 0, 2, 3],
                [1, 2, 3, 3, 4],
                range(4),
                [0, 0, 1, 1, 2],
                range(5),
                [0, 0, 0, 1, 2],
                range(3),
                [0, 0, 0, 1, 2, 3],
            )
        )
        yield k, build(*k)
