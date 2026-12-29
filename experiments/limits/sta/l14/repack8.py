"""Tune carry-five and both three-bit generates with the selected writeback."""

from toponly8 import build as best
from midshare8 import build as carry, GUARD
from random import Random
from itertools import product

CASE = 8
OBSERVED = "按新写回重选生成式和保留点，解除对高三位阻断的固定。两条流程都降至 566 ps。"
HYPOTHESIS = (
    "两条最长路径都经过第 5 位进位。固定最新写回，对照改变中段多数式、两个阻断信号和高段生成门型。"
)
WIN = "在新的写回版本重新选择共享生成和传播条件，确认高位与中段两处扇出。"
MISS = "保留中段共享逻辑后，这一组等价式没有再次改善稳定得分。"


def build(mid, hi, gate, attr, mode, ctrl):
    s = carry(mid, hi, gate, attr, mode, 0)
    t = best(0, 0, 0, 4, 0, 0)
    key = "    // CO is also"
    s = s[: s.index(key)] + t[t.index(key) :]
    expr = [
        "(ph & gl) | gh",
        "gh | (ph & gl)",
        "(gh | ph) & (gh | gl)",
        "top_g | (~kill0 & carry[5])",
    ][ctrl]
    return s.replace("(ph & gl) | gh;", expr + ";")


def generate():
    for p in product(range(4), range(4), [0, 1, 4], [18, 26, 30], [7], [0, 1]):
        yield p, build(*p)
    r = Random(14822)
    for _ in range(182):
        p = [
            r.choice([3, 3, 3, r.randrange(4)]),
            r.choice([2, 2, r.randrange(4)]),
            r.choice([1, 1, 0, 4, 7]),
            r.choice([18, 26, 26, 26, 30, r.randrange(64)]),
            r.choice([7, 7, 3, 15, 39, 35]),
            r.randrange(4),
        ]
        yield p, build(*p)
