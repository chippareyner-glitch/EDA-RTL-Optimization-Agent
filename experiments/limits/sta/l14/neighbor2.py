"""Expand the best adjacent pair of carry fences to a local bit window."""

from fences2 import build, GUARD
from random import Random

CASE = 2
OBSERVED = "扩展邻近保留点只有持平，保留较少约束。"
HYPOTHESIS = (
    "第 17、20 位之间再保留一处进位后面积继续减小。枚举窗口里的进位组合，测试能否合并更多反相器。"
)
WIN = "先以相隔两三位的双点定位局部窗口，再枚举其中的保留组合。"
MISS = "增加邻近点的面积收益已经饱和，保留此前三处进位。"


def generate():
    for n in range(1, 256):
        bits = [13, 14, 15, 16, 18, 19, 21, 22]
        h = 1179648 | sum(1 << j for i, j in enumerate(bits) if n >> i & 1)
        yield [h, 0, 0], build(h, 0, 0)
    r = Random(1428)
    for _ in range(212):
        m = 1179648 | r.choice([1 << 18, 1 << 19, 3 << 18])
        h = m | sum(1 << j for j in r.sample(range(2, 18), r.randrange(1, 4)))
        p = [h, 0, r.choice([0, 0, 0, 1 << r.randrange(1, 23)])]
        yield p, build(*p)
