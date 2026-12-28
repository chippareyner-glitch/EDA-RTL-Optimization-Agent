"""Revisit the carry polarity after changing the group boundaries."""

from front5 import build
from nearby import neighbors

CASE = 5


def generate():
    center = (252, 94, 3, 2, 6, 152, 15, 0, 0)
    for k in neighbors(
        center,
        (
            range(256),
            range(0, 256, 2),
            range(4),
            [1, 3, 4],
            [4, 5, 7],
            range(0, 256, 2),
            range(16),
            range(4),
            [1, 4, 5],
        ),
        260,
        825,
    ):
        yield k, build(*k)
