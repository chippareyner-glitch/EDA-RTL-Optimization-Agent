"""Refine the active-phase carry path. Generate is a subset of the inclusive OR."""

from random import Random
from dual5 import build as dual

CASE = 5


def build(cut, mix, keep, guard, frm, early, inv, swap):
    s = dual(cut, mix, keep, 126, guard, frm, early, 0)
    if inv:
        s = s.replace("    wire [7:0] half_sum = p & ~g;", "    wire [7:0] half_sum = p ^ g;")
    if swap & 1:
        s = s.replace("~valid_out | valid_in", "valid_in | ~valid_out")
    if swap & 2:
        s = s.replace("data_in & data_out[7:0] & {8{more}}", "{8{more}} & data_out[7:0] & data_in")
    return s


def generate():
    rng = Random(623)
    for _ in range(500):
        k = tuple(
            rng.choice(p)
            for p in (
                [4, 5, 5, 5, 6],
                [0, 1, 1, 2, 3],
                [0, 4, 8, 8, 9, 10, 12, 12, 12, 13],
                [0, 1, 2, 3, 4, 5],
                [0, 0, 1, 1, 2],
                [0, 1, 2, 3, 3],
                [0, 0, 0, 1],
                range(4),
            )
        )
        yield k, build(*k)
