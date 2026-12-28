"""Revisit the reduction taps after separating ties at the first bit."""

from tie2 import build as tie, GUARD
from nearby import neighbors

CASE = 2
HYPOTHESIS = "最低位分支改变之后，重新比较首个进位、组传播、末组极性及局部异或。"
WIN = "低位控制变化后，旧的分组最优点可能移动。将分组和舍入条件共同记录。"
MISS = "新低位分支已经足够，保留最早高分解。"


def build(a, b, cut, ctrl, mode, kind, keep, lo, taps, expr):
    s = tie(a, b, cut, ctrl, mode, kind, keep, lo)
    for j, i in enumerate([a, b]):
        if taps >> j & 1:
            s = s.replace(f"(* keep *) wire prop{i}", f"wire prop{i}")
        if taps >> (j + 2) & 1:
            s = s.replace(f"wire c{i} = first", f"(* keep *) wire c{i} = first")
    if taps & 16:
        s = s.replace("wire shared =", "(* keep *) wire shared =")
    for i in range(1, 23):
        if (expr >> i) & 1:
            s = s.replace(f"x[{i}] ^ c{i};", f"(x[{i}] | c{i}) & ~c{i+1};")
    return s


def generate():
    for i in range(1, 23):
        for j in range(i, 23):
            k = (8, 15, 6, 0, 0, 1, 2, 1, 0, (1 << (j + 1)) - (1 << i))
            yield k, build(*k)
    center = (8, 15, 6, 0, 0, 1, 2, 1, 0, 0)
    for k in neighbors(
        center,
        (
            range(6, 12),
            range(12, 20),
            range(2, 9),
            range(8),
            range(6),
            range(4),
            range(4),
            [0],
            range(32),
            [],
        ),
        187,
        926,
    ):
        if k[2] < k[0] < k[1]:
            yield k, build(*k)
