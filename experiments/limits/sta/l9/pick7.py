"""Compare choices of the bitwise carry primitive after shortening the local prefix."""

from local7 import build
from nearby import neighbors

CASE = 7
HYPOTHESIS = "在第五位合并三位局部进位，逐位改变选择器或与或门，联合调整块间传播掩码。"
GUARD = "选择器旁路使用独占传播条件，不能替换为两输入按位或的归约。"
WIN = "局部进位的分组与位级原语存在交互，要在分组变化后重跑一次位级选择。"
MISS = "沿用前组最佳局部路径，无需继续单独改变位级原语。"


def generate():
    center = (5, 3, 1, 110, 2, 0, 3, 15, 16)
    for k in neighbors(
        center,
        (
            [4, 6, 7],
            [2, 4],
            [0, 2],
            [x for x in range(0, 256, 2) if not x & 16],
            range(4),
            [],
            range(4),
            range(64),
            [0, 64, 80],
        ),
        172,
        977,
    ):
        if k[1] < k[0]:
            yield k, build(*k)
