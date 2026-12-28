"""Compare per-boundary mux and AND/OR implementations of group carry-out."""

from random import Random
from itertools import product
from block7 import build

CASE = 7


def generate():
    span = [1, 1, 2, 1, 2]
    for mode, reg in product(range(4), range(64)):
        fold = (mode & 1) * 16 + (mode >> 1) * 64
        k = ([8] * 8, 3, 8, 3, 2, 1, 2, reg, span, 80, fold)
        yield k, build(*k)
    r = Random(817)
    for _ in range(232):
        sp = r.choice([span, span, [1, 1, 2, 1, 3], [1, 2, 1, 2, 1], [2, 1, 2, 1, 2], [1, 2, 1, 1, 3]])
        widths = [8] * 8
        if r.randrange(4) == 0:
            i, j = r.sample(range(8), 2)
            widths[i] += 1
            widths[j] -= 1
        k = (
            (widths,)
            + tuple(
                r.choice(q)
                for q in (
                    [3, 3, 3, 4],
                    [7, 8, 8],
                    [0, 3, 3, 3, 7],
                    [2, 2, 2, 3],
                    [0, 1, 1, 1],
                    [0, 2, 2, 2, 3],
                    [7, 15, 19, 23, 23, 23, 27, 31, 47, 51, 55],
                )
            )
            + (sp, r.choice([0, 16, 64, 80, 124, 124]), r.choice([16, 64, 80, 124, 124]))
        )
        yield k, build(*k)
