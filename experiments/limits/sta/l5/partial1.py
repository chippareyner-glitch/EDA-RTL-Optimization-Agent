"""Split the low four shifts between two complex gates, with selective sharing."""

from random import Random
from share1 import build as shared

CASE = 1


def build(order, left, right, hi, mid, flip, keep_a, keep_b, high, last):
    s = shared(order, left, right, hi, 2, high, flip, mid)
    for name, mask in (("na", keep_a), ("nb", keep_b)):
        for i in range(4):
            wire = f"wire {name}{i} ="
            s = s.replace("(* keep *) " + wire, wire)
            if mask >> i & 1:
                s = s.replace(wire, "(* keep *) " + wire)
    if last:
        # The odd-pair selector already computes the shift-1/3 inputs
        # for z4. For z5 its other arm is always zero at shift 3.
        expr = [
            "",
            "ctrl[0] ? (~ctrl[1] & in[6]) : odd_pair",
            "(~ctrl[0] | (in[6] & ~ctrl[1])) & (ctrl[0] | odd_pair)",
            "(~ctrl[0] & odd_pair) | (d1 & in[6])",
        ][last]
        s = s.replace("(~ctrl[0] & odd_pair) | (d1 & in[6])", expr)
        if last == 3:
            s = s.replace("(d1 & in[7]) | (d0 & in[6])", "~ctrl[1] & (ctrl[0] ? in[7] : in[6])")
    return s


def generate():
    rng = Random(542)
    for _ in range(590):
        k = tuple(
            rng.choice(opts)
            for opts in (
                [(1, 2, 0, 3), (2, 1, 3, 0), (1, 2, 3, 0), (2, 1, 0, 3)],
                [0, 0, 0, 1, 2],
                [0, 0, 0, 1, 2],
                [0, 0, 1, 2],
                [0, 1, 2, 3, 4, 4, 4],
                [0, 0, 6, 9, 15],
                [0, 0, 0, 15, rng.randrange(16)],
                [15, 15, 15, 15, 0, rng.randrange(16)],
                [0, 8, 16, 24, 32, 64, 40, 72],
                [0, 0, 0, 1, 2, 3],
            )
        )
        yield k, build(*k)
