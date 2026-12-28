"""Vary the point where a local carry enters each AND reduction."""

from random import Random
from overlap2 import build as overlap

CASE = 2


def build(a, b, cut, lo, choice, rev, pivots):
    s = overlap(a, b, 0, 0, 7, cut, lo, 10, 2)
    for start, end, pivot in zip((1, a, b), (a, b, 24), pivots):
        seed = "first" if start == 1 else f"c{start}"
        for i in range(start + 1, end):
            pos = s.index(f"wire c{i} = ") + len(f"wire c{i} = ")
            j = start
            if i > start + pivot and choice >> i & 1:
                j = start + pivot
            p = f"c{j}" if j != start else seed
            slice_ = f"x[{i-1}:{j}]"
            expr = f"&{{{p},{slice_}}}" if rev >> i & 1 else f"&{{{slice_},{p}}}"
            s = s[:pos] + expr + s[s.index(";", pos) :]
    return s


def generate():
    r = Random(828)
    for start, end in ((1, 8), (8, 15), (15, 24)):
        for mask in range(1, 1 << (end - start - 1)):
            k = (8, 15, 6, 1, 0, mask << (start + 1), [2, 2, 2])
            yield k, build(*k)
    for _ in range(529):
        k = (
            r.choice([7, 8, 8, 8, 9]),
            r.choice([15, 15, 15, 16, 17]),
            r.choice([4, 5, 6, 6, 6]),
            r.choice([0, 1, 1, 1]),
            r.choice([0, 0, (1 << 24) - 1, r.getrandbits(24)]),
            r.getrandbits(24),
            [r.randint(1, 5) for _ in range(3)],
        )
        yield k, build(*k)
