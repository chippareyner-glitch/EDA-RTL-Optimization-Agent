"""Interleave sum propagation and small ordinary carry multiplexers."""

from parallel_sum import parallel
from pipe_fast import fast
from itertools import product


def make(sizes, w, keep, correct, skip):
    v = parallel(sizes, w, 2, keep, 5, 3) if correct else fast(sizes, w, 2, keep, 5, 3)
    v = v.replace("g[i] | (p[i] & carry[i])", "p[i] ? carry[i] : x[i]")
    if skip:
        v = v.replace("g[L+t] | (p[L+t] & c[t])", "p[L+t] ? c[t] : x[L+t]")
        if skip == 2:
            v = v.replace("assign c[0] = 0;", "assign c[0] = x[L];").replace(
                "gg | (pg & carry[L])", "pg ? carry[L] : gg"
            )
    return v


def generate(i):
    assert i == 7
    for a in product(
        [(28, 18, 18), (24, 20, 20), (22, 21, 21), (16, 16, 16, 16)],
        [3, 4, 5, 6],
        [0, 3],
        [0, 1],
        [0, 1, 2],
    ):
        if len(a[0]) == 4 and not a[3]:
            continue
        if a[0][0] == 24 and a[3]:
            continue
        yield "ma-" + "-".join(map(str, (*a[0], *a[1:]))), make(*a)
