"""Try changes in propagation, carry grouping and alternate nine-slice adders."""

from random import Random
from block7 import build
from nearby import neighbors

CASE = 7


def generate():
    center = ([8] * 8, 3, 8, 3, 2, 1, 2, 31, [1, 1, 2, 1, 2], 124, 0)
    spans = []
    for j in range(5):
        for n in range(1, min(j + 3, 4)):
            sp = center[8].copy()
            sp[j] = n
            spans.append(sp)
    widths = [[8] * 8 for _ in range(14)]
    for i, w in enumerate(widths):
        w[i // 2] += 1
        w[(i // 2 + 1) % 8] -= 1
        if i % 2:
            w.reverse()
    flags = [0, 4, 8, 16, 32, 64, 124, 20, 80]
    for k in neighbors(
        center,
        (
            widths,
            [2, 3, 4, 5],
            [6, 7, 8],
            range(8),
            range(4),
            [0, 1],
            range(4),
            range(64),
            spans,
            flags,
            flags,
        ),
        186,
        839,
    ):
        yield k, build(*k)
    r = Random(859)
    for _ in range(228):
        w = [7] * 9
        w[r.randrange(9)] += 1
        sp = r.choice(
            [
                [1, 1, 2, 1, 2, 1],
                [1, 2, 1, 2, 1, 2],
                [1, 1, 3, 1, 2, 3],
                [r.randrange(1, min(j + 3, 4)) for j in range(6)],
            ]
        )
        k = (
            (w,)
            + tuple(
                r.choice(v)
                for v in (
                    [3, 3, 3, 4],
                    [6, 7, 7],
                    [0, 3, 3, 3, 7],
                    [2, 2, 3],
                    [0, 1, 1, 1],
                    [0, 2, 2, 2],
                    [7, 15, 31, 63, 127],
                )
            )
            + (sp, r.choice([0, 0, 252, 252, r.randrange(256)]), r.choice([0, 0, 0, 252]))
        )
        yield k, build(*k)
