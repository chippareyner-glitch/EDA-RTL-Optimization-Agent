"""Probe single-wire changes around the best fine-grained comparator."""

from random import Random
from grain3 import build, GUARD

CASE = 3
HYPOTHESIS = "固定高低比较切分，在已测最优邻域内逐条翻转比较器连接。"
WIN = "局部翻转要与原切分共同保存，单独搬用极性掩码收益可能消失。"
MISS = "逐位调整已无明显收益，停止这一邻域。"


def generate():
    r = Random(961)
    for cut, a, b, form, z in [(13, 182476, 1077936192, 3, 0), (14, 52428, 1145438208, 4, 1)]:
        for _ in range(220):
            x, y = a, b
            for idx in r.sample(range(62), r.choice([1, 2, 2, 3, 3, 4])):
                if idx < 31:
                    x ^= 1 << idx
                else:
                    y ^= 1 << (idx - 31)
            k = (cut, x, y, form, z)
            yield k, build(*k)
