"""Keep mixed polarity prefix nodes near the slowest two rounding levels."""

from run14 import parent
from random import Random
from itertools import combinations

CASE = 2
OBSERVED = "保留第 17、20 位两处进位，面积少 1.463 µm²，延时多 17 ps。370 份中仅一份超过上轮。"
HYPOTHESIS = "两流程末段出现重复归约和额外反相器。逐点保留高位正或反进位，避免后续逻辑重建已有前缀。"
GUARD = "进位与其反向信号必须精确互补，非法模式全 X、最近偶数低位与其他参数分支保持不变。"
WIN = "先看实际综合中重复的归约，再按消费端所用极性选择中间信号。"
MISS = "局部固定正反进位导致其他前缀额外反相，保留原末段。"


def build(hold, inv, fold):
    s = parent(2)
    for i in range(2, 24):
        if hold >> i & 1:
            a = s.index(f"        wire c{i} = ")
            b = s.index(";", a)
            rhs = s[a:b].split(" = ")[1]
            if inv >> i & 1:
                t = f"        (* keep *) wire kill{i} = ~({rhs});\n        wire c{i} = ~kill{i}"
            else:
                t = f"        (* keep *) wire c{i} = {rhs}"
            s = s[:a] + t + s[b:]
        if fold >> i & 1 and i < 23:
            s = s.replace(f"x[{i}] ^ c{i};", f"(x[{i}] | c{i}) & ~c{i+1};")
    return s


def generate():
    for i in range(2, 24):
        for n in [0, 1]:
            p = [1 << i, n << i, 0]
            yield p, build(*p)
    for i, j in combinations(range(14, 24), 2):
        for t in range(4):
            p = [(1 << i) | (1 << j), ((t & 1) << i) | ((t >> 1) << j), 0]
            yield p, build(*p)
    r = Random(1426)
    for _ in range(184):
        m = sum(1 << j for j in r.sample(range(14, 24), r.randrange(1, 6)))
        p = [m, r.randrange(1 << 24) & m, r.choice([0, 0, 1 << r.randint(16, 22), m])]
        yield p, build(*p)
