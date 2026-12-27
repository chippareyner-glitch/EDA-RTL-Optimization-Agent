"""Target the boundary between four data inputs and a zero-filled multiplexer."""

from itertools import permutations, product
from split_shift import build


def generate(i):
    assert i == 1
    for order, terms, edge, form, mask in product(
        [(1, 0, 2), (0, 1, 2)], permutations(range(4)), [5, 6, 7, 8], [0, 1], [0x30, 0x10]
    ):
        yield (
            "edge-" + "".join(map(str, (*order, *terms, edge, form, mask))),
            build(order, 0, terms, 2, edge, form, mask, 0),
        )
