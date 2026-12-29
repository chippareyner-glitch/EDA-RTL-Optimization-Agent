"""Revisit write enables with two carry implementations measured in the same round."""

from killpair8 import build as paired, GUARD
from residual8 import build as data
from midshare8 import build as grouped
from itertools import product
from random import Random

CASE = 8
OBSERVED = "对两种进位结构重测相同写回。此前落后的中段共享方案反超，最佳用它加上第 2、4 位的提前选择。"
HYPOTHESIS = "比较独立与共享中段两种进位网络，在相同写回条件下重选各差位的提前选择方式。"
WIN = "保留进位网络的两个候选，分别用相同写回样本测试，避免过早放弃面积更小的组合。"
MISS = "更小的生成项网络会拖慢某些写回位，保留分离两组三位阻断的版本。"


def build(path, low, mask, side, form):
    s = [paired(7, 3, 0, 2), grouped(3, 2, 1, 18, 7, 0), grouped(0, 0, 1, 8, 3, 0)][path]
    template = data(low, mask, side, 21, form)
    key = "    // CO is also"
    return s[: s.index(key)] + template[template.index(key) :]


def generate():
    for p in product(range(3), [0, 1, 4, 5, 8, 9], [16, 20, 24, 28, 52], [6, 7], [0, 3]):
        yield p, build(*p)
    r = Random(1489)
    for _ in range(123):
        p = [
            r.randrange(3),
            r.randrange(16),
            r.choice([20, 28, 16, 16, 20]),
            r.randrange(8),
            r.randrange(16),
        ]
        yield p, build(*p)
