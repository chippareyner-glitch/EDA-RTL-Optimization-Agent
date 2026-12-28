"""Retain selected complemented generates around the two short prefix groups."""

from nearby import neighbors
from polarity5 import build

CASE = 5


def generate():
    center = (251, 0, 2, 2, 0, 94, 3, 0)
    for k in neighbors(
        center,
        (
            range(256),
            [0, 1, 2, 4, 8, 12, 16, 32, 64, 128, 192],
            range(4),
            range(3),
            range(4),
            [26, 30, 62, 90, 94, 126, 158, 222, 254],
            range(4),
            range(4),
        ),
        335,
        751,
    ):
        yield k, build(*k)
