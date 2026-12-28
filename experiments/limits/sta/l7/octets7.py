"""Compare power-of-two blocks with local changes around the fastest seven-way split."""

from random import Random
from nearby import neighbors
from six7 import build

CASE = 7


def generate():
    rng = Random(787)
    for _ in range(151):
        k = ([8] * 8, 3) + tuple(
            rng.choice(q)
            for q in (
                [0, 0, 0, 1, 2],
                [3, 4, 5],
                [6, 7, 8],
                [0, 0, 0, 3, 5, 7],
                [2, 3, 3],
                [0, 1, 1],
                [0, 0, 2, 3],
                [3, 7, 15, 31, 63, 63, 63],
                [8, 10, 16, 17, 18, 20, 21, 22, 23, 26, 29, 31],
            )
        )
        yield k, build(*k)
    center = ([10, 9, 9, 9, 9, 9, 9], 3, 0, 3, 9, 0, 3, 1, 0, 31, 8)
    for k in neighbors(
        center,
        (
            [[11, 9, 9, 9, 9, 9, 8], [11, 8, 9, 9, 9, 9, 9], [10, 8, 9, 10, 9, 9, 9]],
            [2, 4],
            [1, 2],
            [4, 5, 6],
            [6, 7, 8],
            [1, 3, 5, 7],
            [0, 1, 2],
            [0],
            [1, 2, 3],
            [3, 5, 7, 15, 23, 27, 29, 30],
            range(16),
        ),
        102,
        788,
    ):
        yield k, build(*k)
