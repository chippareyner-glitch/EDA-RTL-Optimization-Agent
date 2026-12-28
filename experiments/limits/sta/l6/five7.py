"""Five unequal local adders followed by a registered carry across their slices."""

from random import Random
from inc7 import build as inc

CASE = 7


def build(sizes, w, skip, a, b, sums, keep, split, alt):
    s = inc(sizes, w, skip, a, b, sums, keep, split)
    if alt & 1:
        s = s.replace("(* keep *) wire gg", "wire gg")
    if alt & 2:
        s = s.replace("(* keep *) wire pg", "wire pg")
    if alt & 4:
        for i, n in enumerate(sizes[1:-1], 1):
            e = f"((&r1[{n-1}:0]) & chunk{i-1}.cout)"
            s = s.replace(
                f"wire cout = r1[{n}] | {e};",
                f"""(* keep *) wire propagate = &r1[{n-1}:0];
            wire cout = r1[{n}] | (propagate & chunk{i-1}.cout);""",
            )
    return s


def generate():
    rng = Random(671)
    for _ in range(157):
        k = tuple(
            rng.choice(opt)
            for opt in (
                [
                    [16, 12, 12, 12, 12],
                    [12, 13, 13, 13, 13],
                    [13, 13, 13, 12, 13],
                    [13, 12, 13, 13, 13],
                    [14, 12, 12, 13, 13],
                    [15, 12, 12, 12, 13],
                    [13, 13, 13, 13, 12],
                    [14, 12, 12, 12, 14],
                ],
                [3, 3, 3, 4],
                [0, 1, 1, 1, 2],
                [4, 5, 6],
                [8, 9, 10, 11],
                [0, 0, 3, 7, 7],
                [1, 2, 2, 3],
                [0, 0, 1],
                [0, 0, 0, 1, 2, 3, 4, 5, 6, 7],
            )
        )
        yield k, build(*k)
    from nearby import neighbors

    sizes = [
        [13, 13, 13, 13, 12],
        [13, 12, 13, 13, 13],
        [12, 13, 13, 13, 13],
        [13, 13, 12, 13, 13],
        [13, 13, 13, 12, 13],
        [14, 12, 12, 13, 13],
        [16, 12, 12, 12, 12],
        [12, 12, 12, 14, 14],
    ]
    for center in [(sizes[1], 3, 1, 4, 11, 7, 3, 0, 6), (sizes[0], 3, 1, 6, 9, 7, 3, 1, 6)]:
        for k in neighbors(
            center,
            (sizes, [2, 4], [0, 2], range(3, 8), range(8, 13), range(8), range(4), [0, 1], range(8)),
            53,
            center[3],
        ):
            yield k, build(*k)
    center = (sizes[1], 3, 1, 6, 11, 4, 3, 0, 6)
    for k in neighbors(
        center,
        (sizes, [2, 4], [0, 2], range(3, 8), range(8, 13), range(8), range(4), [0, 1], range(8)),
        137,
        75,
    ):
        yield k, build(*k)
