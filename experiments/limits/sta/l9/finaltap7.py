"""Isolate first-stage and group mask variations at the seventh local bit."""

from local7 import build as local
from random import Random

CASE = 7
HYPOTHESIS = "固定第七位旁路，在不同块上选择有利于局部和或有利于传播的实现。"
GUARD = "每块产生相同位宽的和与原始进位，块间传播须独立于旁路实现。"
WIN = "相邻块关键路径不一样，可以采用不对称实现并单独测量。"
MISS = "各块继续使用统一进位实现，避免扩大组合数。"


def build(mask, alt, reg, fold, span, group):
    def base(mask0, boundary, sp, g):
        return local(boundary, sp, 1, mask0, g, 0, 3, reg, fold).split("        begin : chunk")

    primary = base(110, 7, 3, 2)
    other = base(alt, 5 if span == 0 else 7, span or 3, group)
    assert len(primary) == len(other) == 9
    parts = [primary[0]] + [other[i + 1] if mask >> i & 1 else primary[i + 1] for i in range(8)]
    return "        begin : chunk".join(parts)


def generate():
    r = Random(999)
    for _ in range(230):
        k = (
            r.choice([1, 2, 4, 8, 16, 32, 64, 128, 240, 224, 15, 7, r.randrange(256)]),
            r.choice([110, 110, 78, 46, 106, 94, 126, 82]),
            r.choice([15, 15, 15, 7, 23, 31]),
            r.choice([16, 16, 16, 0, 80]),
            r.choice([0, 3, 3, 3, 4]),
            r.choice([2, 2, 2, 0, 1]),
        )
        yield k, build(*k)
