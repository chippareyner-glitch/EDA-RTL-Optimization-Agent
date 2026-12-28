"""Independently choose the chunk widths and local carry-correction taps."""

from random import Random
from five7 import build as five

CASE = 7


def build(sizes, a, b, mode, keep, edge):
    s = five(sizes, 3, 1, a, b, mode, keep, 0, 6)
    for j, n in enumerate(sizes[1:], 1):
        for i, bit in ((a - 1, 1), (b - 1, 2), (n - 1, 4)):
            if not (edge & bit) or i + 1 > n - 1 + int(j == 4):
                continue
            a0 = s.index(f"begin : chunk{j}")
            a1 = s.index(f"assign corrected[{i}] =", a0)
            a2 = s.index(";", a1)
            s = s[:a1] + f"assign corrected[{i}] = (r2[{i}] | inc{i}) & ~inc{i+1}" + s[a2:]
    return s


def generate():
    r = Random(737)
    sizes = [14, 12, 12, 13, 13]
    for _ in range(245):
        w = sizes[:]
        if r.randrange(3):
            i, j = r.sample(range(5), 2)
            w[i] += 1
            w[j] -= 1
        k = (w,) + tuple(
            r.choice(q)
            for q in (
                [5, 6, 6, 6, 6, 7],
                [9, 10, 11, 11, 11],
                [4, 5, 5, 5, 7],
                [2, 3, 3, 3],
                [0, 0, 0, r.randrange(1, 8)],
            )
        )
        yield k, build(*k)
