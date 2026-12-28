"""Retune the local incrementers for cuts where the first two block propagates are registered."""

from nearby import neighbors
from six7 import build

CASE = 7


def generate():
    sizes = [11, 10, 10, 11, 11, 11]
    others = [
        [12, 10, 10, 10, 11, 11],
        [11, 11, 11, 11, 10, 10],
        [12, 9, 10, 11, 11, 11],
        [12, 10, 9, 11, 11, 11],
        [12, 10, 10, 11, 10, 11],
        [12, 10, 10, 11, 11, 10],
        [10, 11, 10, 11, 11, 11],
        [10, 10, 11, 11, 11, 11],
    ]
    for center in [(sizes, 3, 0, 4, 9, 5, 3, 0, 2, 3, 0), (others[0], 3, 1, 5, 8, 0, 2, 1, 2, 3, 0)]:
        for k in neighbors(
            center,
            (
                [sizes] + others,
                [2, 4],
                [0, 1, 2],
                range(3, 7),
                range(7, 11),
                range(8),
                range(4),
                range(2),
                range(4),
                [0, 1, 2, 5, 7, 11, 15],
                [0, 2, 4, 5],
            ),
            135,
            745 + center[2],
        ):
            yield k, build(*k)
