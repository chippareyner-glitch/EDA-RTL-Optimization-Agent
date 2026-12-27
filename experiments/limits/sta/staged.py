"""Place the boundary carry correction in the next stage of a split 64-bit adder."""

from parallel_sum import parallel
from pipe_fast import fast
from itertools import product


def generate(i):
    assert i == 7
    shapes = [
        (24, 20, 20),
        (22, 21, 21),
        (20, 22, 22),
        (18, 23, 23),
        (20, 16, 14, 14),
        (19, 15, 15, 15),
        (18, 16, 15, 15),
        (16, 16, 16, 16),
    ]
    for sizes, w, style, stride in product(shapes, [3, 4, 5], [1, 2], [4, 6]):
        v = parallel(sizes, w, style, 3, stride, 3)
        yield "groups-" + "-".join(map(str, (*sizes, w, style, stride))), v
    for sizes, mask in product(
        [(24, 20, 20), (26, 20, 18), (22, 22, 20), (28, 18, 18)], [1, 2, 3, 4, 5]
    ):
        v = fast(sizes, 4, 2, 3, 6, 3, 0)
        # Keep the first slice fully parallel and let the final bits ripple.
        v = v.replace("i % 4 == 3 && i >= 4", f"i % 4 == 3 && i >= {mask + 3}")
        yield "stagger-" + "-".join(map(str, (*sizes, mask))), v
