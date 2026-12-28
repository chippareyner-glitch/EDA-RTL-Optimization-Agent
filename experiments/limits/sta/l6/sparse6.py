"""Depths 0,1,2,3,4 use addresses 00,01,11,10,10 and one held FULL bit."""

from free6 import build as free
from random import Random

CASE = 6


def build(inv, zero, keep, mode, ff, raw, flag, route, mask):
    s = free(0, inv, zero, 0, 0, 0, keep, mode, 0, 0)
    # Address bit zero is high at depths one and two, both legal write
    # positions for slot 2. At depths three and four slot 2 is protected.
    s = s.replace("EN & (~ptr[1] | ptr[0])", "EN & ptr[0]")
    if raw:
        s = (
            s.replace("wire w2 = EN & ptr[0];", "wire w2 = ~EN | ~ptr[0];")
            .replace("slot2 <= w2 ?", "slot2 <= ~w2 ?")
            .replace("slot2 <= ~w2 ? slot2", "slot2 <= w2 ? slot2")
        )
        if mode == 2:
            s = s.replace("{4{w2}} & dataIn", "{4{~w2}} & dataIn").replace(
                "{4{~w2}} & slot2", "{4{w2}} & slot2"
            )
    if route:
        s = s.replace("wire w1 = EN & ~ptr[1];", "wire w1 = (EN & ~RW) & ~ptr[1];")
    if mask:
        s = s.replace("wire w3 = EN & ~FULL;", "wire w3 = (EN & ~RW) & ~FULL;")
    f = "RW ? (EMPTY & full_now) : ((~ptr[0] & ptr[1]))"
    n = [
        f,
        "(~RW | EMPTY) & (~ptr[0] & ptr[1])",
        "(EMPTY & full_now) | (~RW & ~ptr[0] & ptr[1])",
        "(~ptr[0] & ptr[1]) & (~RW | ptr[0])",
    ][flag]
    if ff:
        s = s.replace("output reg FULL", "output FULL")
        s = s.replace(
            "    assign EMPTY", "    reg not_full;\n    assign FULL = ~not_full;\n    assign EMPTY"
        )
        s = s.replace("FULL <= " + f + ";", "not_full <= ~(" + n + ");")
    else:
        s = s.replace("FULL <= " + f + ";", "FULL <= " + n + ";")
    return s


def generate():
    rng = Random(622)
    for inv in range(4):
        for zero in range(7):
            for keep in (0, 1, 15):
                for ff in (0, 1):
                    k = (inv, zero, keep, 0, ff, 0, 0, 0, 0)
                    yield k, build(*k)
    for _ in range(451):
        k = tuple(
            rng.choice(q)
            for q in (
                range(4),
                range(7),
                range(16),
                [0, 0, 1, 2],
                range(2),
                range(2),
                range(4),
                [0, 0, 0, 1],
                [0, 0, 0, 1],
            )
        )
        yield k, build(*k)
