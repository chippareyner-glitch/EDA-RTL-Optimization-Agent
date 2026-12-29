"""Feed the retained 17 and 20 carries from earlier shared data reductions."""

from fences2 import build as pin, GUARD
from itertools import product
from random import Random

CASE = 2
OBSERVED = "命中来自在 17 与 20 位之间再保留一处进位。提前归约数据的尝试没有胜出。"
HYPOTHESIS = (
    "保留第 17 和 20 位后出现串联四输入与门。把前一个与门的数据位并入已有分组，使晚到控制只经过小门。"
)
WIN = "根据相邻保留点的实际门型调整分组，把数据归约移到控制之前。"
MISS = "较窄与门需要额外前缀，仍取两个原始的保留点。"


def build(left, right, mask, keep, fold):
    s = pin(1179648 | mask, 0, fold)
    for j, (i, lo) in enumerate([(17, left), (20, right)]):
        if not lo:
            continue
        key = f"wire c{i} = "
        a = s.index(key)
        a = s.rindex("\n", 0, a) + 1
        b = s.index(";", a)
        attr = "(* keep *) " if keep >> j & 1 else ""
        prefix = [
            "prop15 & (&x[%d:15])" % (i - 1),
            "prop8 & (&x[%d:8])" % (i - 1),
            f"&x[{i-1}:1]",
            f"shared & (&x[{i-1}:6])",
            f"&x[{i-1}:15]",
        ][lo - 1]
        seed = "c15" if lo == 5 else "first"
        text = (
            f"        {attr}wire data{i} = {prefix};\n        (* keep *) wire c{i} = {seed} & data{i}"
        )
        s = s[:a] + text + s[b:]
    return s


def generate():
    for m in [1 << i for i in range(2, 24) if i not in (17, 20)]:
        yield [0, 0, m, 0, 0], build(0, 0, m, 0, 0)
    for i, j in product(range(1, 23), range(1, 6)):
        m = ((1 << j) - 1) << i
        if m < 1 << 23:
            yield [0, 0, 0, 0, m], build(0, 0, 0, 0, m)
    for a, b, k in product(range(6), range(6), range(4)):
        p = [a, b, 0, k, 0]
        yield p, build(*p)
    r = Random(1427)
    for _ in range(167):
        p = [
            r.randrange(6),
            r.choice([0, 0, 0, r.randrange(1, 6)]),
            r.choice([0, 1 << r.randrange(2, 23)]),
            r.randrange(4),
            r.choice([0, 0, 1 << r.randint(1, 22)]),
        ]
        yield p, build(*p)
