"""Revisit comparator polarity inside each group after the split."""

from tiers3 import build
from random import Random

CASE = 3
from tiers3 import GUARD

HYPOTHESIS = "只改动三段比较器内少数决定位的输入及最高段门控，测试段内极性和进位选择的相互影响。"
WIN = "保留三段选择并固定临界位的极性。"
MISS = "单点翻转的收益已经耗尽，暂不扩展掩码。"


def generate():
    r = Random(1023)
    for i in range(31):
        for x, y in [(0, 1), (1, 0), (1, 1)]:
            k = (12, 11, 0x55555555 ^ (x << i), 0x44440000 ^ (y << i), 0, 3, 9, 2)
            yield k, build(*k)
    for j in range(148):

        def change():
            return sum(1 << i for i in r.sample(range(31), r.choice([0, 1, 2, 4])))

        k = (
            r.choice([11, 12, 12, 12, 13]),
            r.choice([10, 11, 11, 11, 12]),
            0x55555555 ^ change(),
            0x44440000 ^ change(),
            0,
            3,
            r.choice([0, 1, 2, 3, 9]),
            2,
        )
        yield k, build(*k)
