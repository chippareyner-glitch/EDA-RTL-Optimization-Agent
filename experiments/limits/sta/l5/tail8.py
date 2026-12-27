"""Select a carry implementation for the high bits independently from the comparator."""

from random import Random
from fold8 import build as fold

CASE = 8


def build(cut, split, keep, msb, ctr, select, style, gate, ms):
    s = fold(cut, 3, 2, select, 0, keep, msb, ctr)
    s = s.replace(f"t < {cut} ?", f"t < {split} ?")
    if style:
        s = s.replace("g[t] | (p[t] & carry[t])", "(g[t] | carry[t]) & p[t]")
    if gate:
        s = s.replace("start_cnt & CO", ["", "~hold & CO", "(advance | finish) & CO"][gate])
    if ms:
        # The low seven sum bits feed both the shifted and final remainder.
        # Bit seven only appears in an unshifted result.
        s = s.replace(
            "wire [7:0] sub = r ^ delta;",
            "wire [7:0] sub = {r[7] ^ NEG_DIVISOR[7] ^ carry[7], r[6:0] ^ delta[6:0]};",
        )
    return s


def generate():
    rng = Random(808)
    for _ in range(307):
        k = tuple(
            rng.choice(opts)
            for opts in (
                [3, 3, 3, 4],
                [2, 3, 3, 4, 5, 6],
                [1, 3, 8, 9, 9, 10, 11, 13, 25],
                [0, 1, 1, 1, 2, 3],
                [1, 2, 2, 2, 3],
                [1, 2, 2, 2, 3],
                [0, 0, 1],
                [0, 0, 0, 1, 2],
                [0, 0, 1],
            )
        )
        yield k, build(*k)
    from nearby import neighbors

    center = (3, 3, 3, 1, 2, 2, 0, 2, 0)
    for k in neighbors(
        center,
        (
            range(2, 7),
            range(1, 8),
            range(32),
            range(4),
            range(1, 4),
            range(1, 5),
            range(2),
            range(3),
            range(2),
        ),
        78,
        8,
    ):
        yield k, build(*k)
