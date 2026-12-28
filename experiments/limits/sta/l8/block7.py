"""Reduce the carry depth at selected group boundaries using two- or three-block prefixes."""

from random import Random
from six7 import build as base

CASE = 7


def build(widths, a, b, form, keep, split, method, register, spans, hold, fold):
    s = base(widths, 3, 0, a, b, form, keep, split, method, register, 0)
    for i, span in enumerate(spans, 2):
        if span == 1:
            continue
        j = i - span + 1
        assert j >= 1
        g = f"chunk{j}.r1[{widths[j]}]"
        p = f"chunk{j}.propagate"
        for q in range(j + 1, i + 1):
            pg, gg = f"chunk{q}.propagate", f"chunk{q}.r1[{widths[q]}]"
            if fold >> q & 1:
                g = f"({pg} ? ({g}) : {gg})"
            else:
                g = f"({gg} | ({pg} & {g}))"
            p = f"{pg} & {p}"
        attr = "(* keep *) " if hold >> i & 1 else ""
        start = s.index("            wire cout =", s.index(f"begin : chunk{i}"))
        end = s.index(";", start)
        s = s[:start] + f"""            {attr}wire block_g = {g};
            {attr}wire block_p = {p};
            wire cout = block_g | (block_p & chunk{j-1}.cout)""" + s[end:]
    return s


def generate():
    rng = Random(870)
    for _ in range(282):
        spans = rng.choice(
            [
                [1, 1, 2, 1, 2],
                [1, 2, 1, 2, 3],
                [2, 1, 2, 1, 2],
                [1, 1, 3, 2, 3],
                [2, 2, 2, 3, 2],
                [rng.randint(1, min(i, 3)) for i in range(2, 7)],
            ]
        )
        w = [8] * 8
        if rng.randrange(6) == 0:
            i, j = rng.sample(range(8), 2)
            w[i] += 1
            w[j] -= 1
        k = (
            (w,)
            + tuple(
                rng.choice(p)
                for p in (
                    [3, 3, 3, 4, 5],
                    [6, 7, 8, 8],
                    [0, 3, 3, 3, 5, 7],
                    [2, 2, 2, 3],
                    [0, 1, 1, 1],
                    [0, 2, 2, 2, 3],
                    [3, 7, 7, 7, 11, 15, 23, 31, 63],
                )
            )
            + (
                spans,
                rng.choice([0, 0, 0, 0, 124, rng.randrange(128)]),
                rng.choice([0, 0, 0, 0, 124, rng.randrange(128)]),
            )
        )
        yield k, build(*k)
