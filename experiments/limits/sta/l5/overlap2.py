"""Share a partial group reduction between the two carry taps at an independent boundary."""

from random import Random
from guard2 import build as guard

CASE = 2


def build(a, b, ctrl, lsb, style, cut, lo, mask, mode):
    s = guard(a, b, ctrl, lsb, 2, style, 0, 0, 0)
    start = s.index(f"        (* keep *) wire prop{a}")
    end = s.index("\n", s.index(f"wire c{a} =", start))
    seed = "first" if lo else "advance"
    keep = lambda m: "(* keep *) " if mask & m else ""
    defs = f"        {keep(1)}wire shared = &x[{cut-1}:{lo}];\n"
    left = f"(&x[{a-1}:{cut}])"
    right = f"(&x[{b-1}:{cut}])"
    defs += f"        {keep(2)}wire prop{a} = shared & {left};\n"
    defs += f"        {keep(4)}wire c{a} = {seed} & prop{a};"
    s = s[:start] + defs + s[end:]
    start = s.index(f"        (* keep *) wire prop{b}")
    end = s.index("\n", s.index(f"wire c{b} =", start))
    prefix = [f"shared & {right}", f"{right} & shared", f"prop{a} & (&x[{b-1}:{a}])"][mode]
    defs = f"        {keep(8)}wire prop{b} = {prefix};\n"
    defs += f"        {keep(16)}wire c{b} = {seed} & prop{b};"
    return s[:start] + defs + s[end:]


def generate():
    rng = Random(252)
    for _ in range(458):
        a = rng.choice([6, 7, 7, 8, 8, 9, 10])
        k = (
            a,
            rng.choice([15, 16, 17, 17, 18, 18, 19]),
            rng.choice([0, 1, 2, 3, 5, 5, 5, 7]),
            rng.choice([0, 0, 1, 1, 1, 2, 3]),
            rng.choice([0, 0, 0, 0, 1, 2, 4, 7]),
            rng.randrange(3, a),
            rng.randrange(2),
            rng.choice([9, 10, 11, 13, 15, 25, 26, 27, 29, 30, 31]),
            rng.choice([0, 1, 2]),
        )
        yield k, build(*k)
    from nearby import neighbors

    center = (8, 15, 0, 1, 7, 6, 1, 10, 2)
    for k in neighbors(
        center,
        (
            range(5, 12),
            range(11, 22),
            range(8),
            range(4),
            range(8),
            range(2, 9),
            range(2),
            range(32),
            range(3),
        ),
        330,
        2,
    ):
        if k[5] < k[0] < k[1]:
            yield k, build(*k)
