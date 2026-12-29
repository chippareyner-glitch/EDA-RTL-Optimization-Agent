"""Vary the prefix predecessor of individual carries after extracting tie logic."""

from random import Random
from run13 import parent

CASE = 2
HYPOTHESIS = "锁定半值分支和组传播后，让各进位独立选择已经算出的前缀，缩短末组的等待。"
GUARD = "从第 j 位进位跨到 i 时，必须覆盖从 j 到 i−1 的全部数据位。非法模式、舍入符号和参数分支不变。"
WIN = "按迟到的进位逐点选择起点，固定首位逻辑后重新审查前缀共享。"
MISS = "改变个别前缀会同时影响复用和位，评估后的净收益未超过原分组。"


def build(pred, hold):
    s = parent(2)
    for i, j in enumerate(pred):
        if not j:
            continue
        a = s.index(f"wire c{i} = ")
        name = "first" if j == 1 else f"c{j}"
        k = "(* keep *) " if hold >> i & 1 else ""
        val = f"&{{x[{i-1}:{j}],{name}}}"
        s = s[:a] + f"{k}wire c{i} = {val}" + s[s.index(";", a) :]
    return s


def generate():
    for lo, hi in [(1, 8), (8, 15), (15, 24)]:
        for i in range(lo + 1, hi):
            for j in range(1, i):
                if j == lo:
                    continue
                v = [0] * 24
                v[i] = j
                yield [v, 0], build(v, 0)
    r = Random(1302)
    for _ in range(201):
        v = [0] * 24
        hold = 0
        for i in r.sample(
            [3, 4, 5, 6, 7, 9, 10, 11, 12, 13, 14, 16, 17, 18, 19, 20, 21, 22, 23], r.randint(2, 6)
        ):
            v[i] = r.randrange(max(1, i - 9), i)
            if r.randrange(4) == 0:
                hold |= 1 << i
        yield [v, hold], build(v, hold)
