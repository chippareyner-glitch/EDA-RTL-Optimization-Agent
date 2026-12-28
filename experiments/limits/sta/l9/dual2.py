"""Sample two independent groups of late-bit half-adder factorizations."""

from refine2 import build, GUARD
from random import Random

CASE = 2
HYPOTHESIS = "在中段相邻位复用进位的基础上，再给高低两段分别开一小段复用窗口。"
WIN = "优先在已有分组附近尝试短窗口，不要把所有位都强制换成同一种结构。"
MISS = "保留单段复用并停止扩大窗口。"


def generate():
    r = Random(928)
    for mask in (57344, 30720):
        for j in range(1, 23):
            for n in range(j, min(j + 6, 23)):
                bits = mask ^ ((1 << (n + 1)) - (1 << j))
                k = (8, 15, 6, 0, 0, 1, 2, 1, 0, bits)
                yield k, build(*k)
    for _ in range(238):
        bits = r.choice([57344, 30720, 28672, 24576]) ^ sum(
            1 << n for n in r.sample(range(1, 23), r.randint(1, 5))
        )
        k = (8, 15, 6, 0, r.choice([0, 0, 0, 2, 3]), r.choice([1, 1, 1, 3]), 2, 1, 0, bits)
        yield k, build(*k)
