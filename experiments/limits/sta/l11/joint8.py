"""Co-optimize a local bypass with adjacent remainder selection."""

from random import Random
from bypass8 import build as base, GUARD

CASE = 8
HYPOTHESIS = "加入位 1 到 4 的旁路后，复测各余数位的写回，比较先算差值和门控异或。"
WIN = "新增旁路后重选周围的余数写回逻辑。"
MISS = "旁路收益已由原来的门型实现，无需扩大组合。"


def build(mask, keep, orient, op, swap):
    s = base(5, 1, 3, keep, 3, orient)
    for i in range(7):
        a = s.index(f"    assign next_r[{i}] = ")
        b = s.index(";", a)
        x, d, f = f"r[{i}]", f"delta[{i}]", f"sub[{i}]"
        v = (
            f"{x} ^ (CO & {d})"
            if mask >> i & 1
            else [f"({f} | ~CO) & ({x} | CO)", f"({f} & CO) | ({x} & ~CO)", f"CO ? {f} : {x}"][op]
        )
        s = s[:a] + f"    assign next_r[{i}] = {v}" + s[b:]
    if swap:
        s = s.replace("(ph & gl) | gh", "gh | (ph & gl)")
    return s


def generate():
    for mask in range(128):
        p = (mask, 1, 0, 0, 0)
        yield p, build(*p)
    r = Random(1118)
    for _ in range(164):
        p = (
            r.choice([24, 24, 24, 26, 8, 16, 48, r.randrange(128)]),
            r.choice([1, 1, 1, 5, 9, 0]),
            r.randrange(8) * 4,
            r.choice([0, 0, 1, 2]),
            r.randrange(2),
        )
        yield p, build(*p)
