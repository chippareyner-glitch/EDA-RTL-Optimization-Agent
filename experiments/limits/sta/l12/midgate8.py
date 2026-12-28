"""Optimize the newly unfrozen generate term under the chosen counter and hold."""

from itertools import product
from random import Random
from anchors8 import build as freed

CASE = 8
HYPOTHESIS = "中段生成项不再固定后，改写逐位进位的等价形式，检查商位和差位能否共享部分门。"
GUARD = "或传播只能用于生成项与传播项的与或式。保留低两位复位后隔离未知除数的逻辑。"
WIN = "先解除限制再局部重排逻辑，验证被综合器跨组重写后的收益。"
MISS = "取消保留属性后，继续改写进位组合未提高净分，保留先前映射。"


def build(orient, form, high, mask):
    s = freed(mask)

    def chain(lo, hi, flags):
        value = f"g[{lo}]"
        for j in range(lo + 1, hi + 1):
            if flags >> j & 1:
                value = f"(p[{j}] & (g[{j}] | {value}))"
            else:
                value = f"(g[{j}] | (p[{j}] & {value}))"
        return value

    def setwire(name, value):
        nonlocal s
        key = f"wire {name} = "
        a = s.index(key) + len(key)
        s = s[:a] + value + s[s.index(";", a) :]

    setwire("gen_mid", chain(1, 4, orient))
    setwire(
        "next_carry",
        [
            "(pass_mid | gen_mid) & (seed | gen_mid)",
            "gen_mid | (pass_mid & seed)",
            "(pass_mid & seed) | gen_mid",
        ][form],
    )
    setwire("gh", chain(2, 7, high))
    return s


def generate():
    for o, f, k in product(range(8), range(3), [16, 20]):
        p = [o * 4, f, 200, k]
        yield p, build(*p)
    for h, o in product(range(32), [0, 8, 16, 24]):
        p = [o, 0, h * 8, 20]
        yield p, build(*p)
    r = Random(12821)
    for _ in range(74):
        p = [r.randrange(8) * 4, r.randrange(3), r.randrange(32) * 8, r.choice([16, 20, 21, 22, 28])]
        yield p, build(*p)
