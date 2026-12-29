"""Use shared terminal qualifiers for selected bits after the high write has moved."""

from cap8 import build as cap, GUARD
from itertools import product
from random import Random

CASE = 8
HYPOTHESIS = "最高两位分离后，将停顿和末拍的试减控制共享至其他差位，重新选择进位门型。"
WIN = "相同的写回方向可复用一次选择信号，按输入到达时间挑选相邻位。"
MISS = "差位共享条件引入的额外扇出没有净收益，保留最高两位的变换。"


def build(adv, tail, form, mask, keep):
    s = cap(0, 1, form, keep)
    for j in range(6):
        if adv >> j & 1:
            s = s.replace(
                f"(advance & next_r[{j}])", f"((shift_one & sub[{j}]) | (shift_zero & r[{j}]))"
            )
        if tail >> j & 1:
            s = s.replace(f"(stay & next_r[{j}])", f"((tail_one & sub[{j}]) | (tail_zero & r[{j}]))")
    return s.replace("8'd3;", f"8'd{mask};")


def generate():
    for a, t in product([0, 1, 2, 3, 4, 8, 12, 16, 32, 48, 56, 63], repeat=2):
        p = [a, t, 0, 3, 1]
        yield p, build(*p)
    r = Random(1382)
    for _ in range(156):
        p = [
            r.randrange(64),
            r.randrange(64),
            r.randrange(4),
            r.choice([3, 3, 7, 15, 35, 47]),
            r.choice([1, 1, 1, 0, 5, 17, 49]),
        ]
        yield p, build(*p)
