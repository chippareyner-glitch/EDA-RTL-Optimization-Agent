"""Choose the propagate source independently on each bit of a carry bypass."""

from random import Random
from prefix5 import build as prefix

CASE = 5


def build(carry, frm, mid, high, mask, mode):
    s = prefix(2, 5, 6, carry, frm, 1, mask, 0, mode)
    for a, b, keys, old in [(2, 4, mid, "raw_p"), (6, 7, high, "p")]:
        bits = ["p", "raw_p", "half_sum"]
        new = " & ".join(bits[(keys // (3 ** (i - a))) % 3] + f"[{i}]" for i in range(b, a - 1, -1))
        s = s.replace(f"&{old}[{b}:{a}];", f"{new};")
    return s


def generate():
    rng = Random(655)
    for _ in range(485):
        k = tuple(
            rng.choice(p)
            for p in (
                [26, 30, 30, 30, 62, 22],
                [152, 152, 152, 88, 92, 24, 156, 216, 220, rng.randrange(256)],
                [13, 13, 12, 12, 10, 4, rng.randrange(27)],
                [0, 0, 0, 0, 1, 3, 6, 8],
                [15, 15, 15, 15, 14, 13, 11],
                [0, 0, 0, 1, 2, 3],
            )
        )
        yield k, build(*k)
