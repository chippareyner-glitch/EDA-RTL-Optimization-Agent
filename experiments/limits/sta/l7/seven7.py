"""Seven independent sums. Use pairs of groups on the carry path between pipeline stages."""

from random import Random
from six7 import build

CASE = 7


def generate():
    rng = Random(777)
    for _ in range(197):
        sizes = [9] * 7
        if rng.randrange(3) == 0:
            sizes[0] += 1
        else:
            sizes[rng.randrange(7)] += 1
        k = (sizes, 3) + tuple(
            rng.choice(o)
            for o in (
                [0, 0, 0, 1, 1, 2],
                [3, 4, 4, 5],
                [7, 8, 8, 9],
                [0, 0, 3, 4, 5, 5, 7],
                [2, 3, 3, 3],
                [0, 0, 1],
                [0, 2, 2, 2],
                [1, 3, 3, 3, 7, 7, 15, 31],
                [4, 5, 8, 10, 10, 11, 12, 14, 15],
            )
        )
        yield k, build(*k)
