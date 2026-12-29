"""Retune the low and middle carry partitions around the fixed high taps."""

from refine2 import build as prefix
from fences2 import GUARD
from itertools import product
from random import Random

CASE = 2
OBSERVED = "重选舍入模式和分组边界未追回 17 ps，保留原首进位。"
HYPOTHESIS = (
    "高位有了固定的三个进位后，重新选低段与中段边界、半值控制和半加器复用位置，找回 17 ps 的附加延时。"
)
WIN = "保留末段吸收反相器的进位点，再按新边界选择低段传播前缀。"
MISS = "改动其他段会破坏高位共享，保留已有进位点。"


def build(a, b, d, h, kind, expr, mode, ctrl, mask):
    s = prefix(a, b, d, ctrl, mode, kind, 2, 1, 0, expr)
    for j in (17, h, 20):
        if j == 0:
            continue
        key = f"wire c{j} ="
        assert s.count(key) == 1
        s = s.replace(key, "(* keep *) " + key)
    if mask & 1:
        s = s.replace("wire advance =", "(* keep *) wire advance =")
    if mask & 2:
        s = s.replace("(* keep *) wire first =", "wire first =")
    if mask & 4:
        s = s.replace("wire shared =", "(* keep *) wire shared =")
    return s


def generate():
    for a, b, d, h in product(range(6, 11), range(12, 17), [3, 4, 5, 6, 7, 8], [18, 19]):
        if d >= a:
            continue
        p = [a, b, d, h, 1, 57344, 0, 0, 0]
        yield p, build(*p)
    for h, k, m, c in product([18, 19], [0, 1], range(6), range(8)):
        p = [8, 15, 6, h, k, 57344, m, c, 0]
        yield p, build(*p)
    r = Random(1429)
    for _ in range(140):
        p = [
            r.choice([8, 8, 7, 9]),
            r.choice([15, 15, 14, 16]),
            r.choice([6, 6, 5]),
            r.choice([18, 19]),
            1,
            r.choice([0, 57344, 30720, 57344]),
            r.choice([0, 0, 0, 1, 2]),
            0,
            r.randrange(8),
        ]
        yield p, build(*p)
