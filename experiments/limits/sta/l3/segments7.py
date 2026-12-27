"""Rebalance the parallel upper carry corrections around an unequal first slice."""

from mux_add import make
from itertools import product

CASE = 7


def build(sizes, w, skip, stride):
    s = make(sizes, w, 3, 1, skip)
    if stride != 5:
        from parallel_sum import parallel

        v = parallel(sizes, w, 2, 3, stride, 3)
        for i in range(len(sizes)):
            start = f"begin : chunk{i}"
            lo = s.index("            reg [", s.index(start))
            a = v.index("            reg [", v.index(start))
            end = "        end\n"
            b = v.index(end, v.index("assign final_sum", a))
            hi = s.index(end, s.index("assign final_sum", lo))
            s = s[:lo] + v[a:b] + s[hi:]
    return s


def generate():
    for sizes in [
        (16, 16, 16, 16),
        (17, 16, 16, 15),
        (18, 16, 16, 14),
        (19, 15, 15, 15),
        (20, 16, 14, 14),
        (22, 14, 14, 14),
        (21, 22, 21),
        (23, 21, 20),
        (24, 20, 20),
    ]:
        for w, skip, stride in product([3, 4], [0, 1, 2], [5, 6]):
            k = (sizes, w, skip, stride)
            yield k, build(*k)
