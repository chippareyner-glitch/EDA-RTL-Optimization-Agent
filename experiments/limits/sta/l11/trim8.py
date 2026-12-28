"""Keep the improved prefix and revisit neighbor gate forms at its inputs and output."""

from random import Random
from joint8 import build as joint, GUARD

CASE = 8
HYPOTHESIS = "保留中段进位旁路，在进位差值选择两侧重新分配直接二选一与门控异或，并调整高位进位逻辑。"
WIN = "记录旁路改变后同时获益的门型，只围绕有效边界继续。"
MISS = "旁路和写回交互已充分利用，保留较早的实测高分。"


def build(mask, orient, top, keep, op, swap):
    s = joint(mask, keep, orient, op, swap)
    a = s.index("wire gh = ") + len("wire gh = ")
    b = s.index(";", a)
    v = "g[2]"
    for j in range(3, 8):
        v = f"p[{j}] & (g[{j}] | ({v}))" if top >> j & 1 else f"g[{j}] | (p[{j}] & ({v}))"
    return s[:a] + v + s[b:]


def generate():
    for m in range(128):
        p = (m, 8, 200, 5, 2, 0)
        yield p, build(*p)
    for i in range(32):
        for o in [0, 8, 16, 24]:
            p = (58, o, i * 8, 5, 2, 0)
            yield p, build(*p)
    r = Random(1138)
    for _ in range(145):
        p = (
            58 ^ (1 << r.randrange(7)),
            r.choice([0, 8, 8, 8, 16, 24]),
            r.choice([200, 200, 200, r.randrange(32) * 8]),
            r.choice([5, 5, 5, 1, 9, 4]),
            r.choice([0, 2, 2, 2]),
            r.randrange(2),
        )
        yield p, build(*p)
