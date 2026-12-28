"""Mix half-adder factorizations inside the three rounding prefix groups."""

from random import Random
from overlap2 import build as overlap

CASE = 2


def build(a, b, cut, bits, control, mask, lo, sign):
    s = overlap(a, b, control, 0, 7, cut, lo, mask, 2)
    for i in range(1, 23):
        if bits >> i & 1:
            s = s.replace(f"x[{i}] ^ c{i};", f"(x[{i}] | c{i}) & ~c{i+1};")
    if sign:
        s = s.replace(
            "(rnd_mode_i == 3'b010)", ["", "(~illegal & m1 & ~m0)", "(~m2 & m1 & ~m0)"][sign]
        )
    return s


def generate():
    for i in range(1, 23):
        for j in range(i, 23):
            k = (8, 15, 6, ((1 << (j + 1)) - 1) ^ ((1 << i) - 1), 0, 10, 1, 0)
            yield k, build(*k)
    r = Random(623)
    for _ in range(367):
        b = r.choice([15, 15, 15, 16, 17])
        bits = r.randrange(1 << 23) & r.randrange(1 << 23)
        k = (
            r.choice([7, 8, 8, 8, 9]),
            b,
            r.choice([4, 5, 6, 6, 6]),
            bits,
            r.choice([0, 0, 0, 2, 5, 7]),
            r.choice([10, 10, 10, 11, 14, 26]),
            r.choice([0, 1, 1, 1, 1]),
            r.choice([0, 0, 0, 1, 2]),
        )
        yield k, build(*k)
