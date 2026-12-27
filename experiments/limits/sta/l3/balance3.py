"""Tune the comparison cut when only the propagated mask is needed for signs."""

from random import Random
from itertools import product
from reuse3 import build as compare

CASE = 3


def build(w, first, cut, operand, form, hold, adjust):
    s = compare(w, first, cut, operand, 1, form, hold)
    if adjust == 1:
        s = s.replace("wire [M-1:0] p = x ^ {M{same}};", "wire [M-1:0] p = A ^ (B ^ {M{same}});")
    elif adjust == 2:
        s = s.replace("wire [M-1:0] p = x ^ {M{same}};", "wire [M-1:0] p = B ^ (A ^ {M{same}});")
    if adjust and operand:
        s = s.replace("    wire [M-1:0] x = A ^ B;\n", "")
    return s


def generate():
    grid = list(
        product(
            [4, 5, 6],
            range(5),
            [8, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19],
            [0, 1],
            [0, 1],
            [0, 1, 3],
            [0, 1, 2],
        )
    )
    for k in Random(503).sample(grid, 300):
        yield k, build(*k)
