"""Separate write masks and storage polarity decisions within each stack."""

from random import Random
from partial6 import build as base

CASE = 6


def build(modes, inv, keep, ctrl, mid, flag, flip, gate, code):
    polar = sum((m < 4) << i for i, m in enumerate(modes))

    def variant(mode):
        return base(polar, inv, mode, keep, ctrl, mid, flag, flip, gate, code)

    s = variant(3)
    for i, mode in enumerate(modes, 1):
        if mode < 3:
            start = f"        inv{i} <= "
            assert start in s
            expr = variant(mode).split(start)[1].split(";")[0]
            s = s[: s.index(start)] + start + expr + s[s.index(";", s.index(start)) :]
        elif mode == 5:
            s = s.replace(
                f"slot{i} <= w{i} ? dataIn : slot{i};",
                f"slot{i} <= ({{4{{w{i}}}}} & dataIn) | ({{4{{~w{i}}}}} & slot{i});",
            )
    return s


def generate():
    from itertools import product

    for modes in product(range(6), repeat=3):
        k = (list(modes), 0, 0, 0, 2, 2, 0, 0, 0)
        yield k, build(*k)
    r = Random(806)
    for _ in range(456):
        modes = [
            r.choice(v)
            for v in ([0, 1, 2, 3, 3, 3, 4, 5], [0, 1, 2, 3, 4, 4, 4, 5], [0, 1, 2, 3, 3, 3, 4, 5])
        ]
        k = (modes,) + tuple(
            r.choice(v)
            for v in (
                [0, 0, 0, 2, 4, 6],
                range(8),
                [0, 0, 0, 1],
                [1, 2, 2],
                [2, 2, 3],
                [0, 0, 4, 6],
                [0, 0, 0, 3],
                [0, 0, 0, 4, 8],
            )
        )
        yield k, build(*k)
