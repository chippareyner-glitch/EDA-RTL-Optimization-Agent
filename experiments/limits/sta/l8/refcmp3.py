"""Probe neighbours of a split comparator with balanced sign logic."""

from mixcmp3 import build
from nearby import neighbors

CASE = 3


def generate():
    center = (14, 12, 0, 0, 4, 0, 4, 1)
    for k in neighbors(
        center,
        (range(11, 19), range(16), range(16), range(16), range(16), range(2), range(6), range(4)),
        190,
        853,
    ):
        yield k, build(*k)
