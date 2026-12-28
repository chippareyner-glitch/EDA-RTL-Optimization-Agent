"""Choose comparator data polarity and select reuse at finer granularity."""

from random import Random
from mixcmp3 import build as coarse

CASE = 3
HYPOTHESIS = "逐位选择比较输入的极性和传播信号，测试四位周期是否限制了比较器的布线选择。"
GUARD = "只有异号才使用比较结果。输入位不同时 A 等于 B 的反相，同号和零值符号仍需另验。"
WIN = "在得分较高的掩码附近翻转单个输入，核对比较与幅值路径的相互影响。"
MISS = "保留四位周期，改试进位旁路边界。"


def build(cut, select, gates, mode, zero):
    s = coarse(cut, 12, 0, 0, 4, 0, mode, zero)
    a = s.index("        localparam integer PICK")
    b = s.index("        if (i==CUT)", a)
    body = f"""        localparam [30:0] PICK = 31'h{select:08x};
        localparam [30:0] MASK = 31'h{gates:08x};
        wire decision = PICK[i % 31] ? A[i] : ~B[i];
        wire differ = MASK[i % 31] ? x[i] : p[i];
"""
    return s[:a] + body + s[b:]


def generate():
    r = Random(933)
    sel = 0xCCCC
    ctrl = 0x44440000 & ~0x1FFFF
    for i in range(31):
        for j in range(3):
            k = (14, sel ^ ((j != 1) << i), ctrl ^ ((j != 0) << i), 4, 1)
            yield k, build(*k)
    for _ in range(310):
        perturb = lambda: sum(1 << i for i in r.sample(range(31), r.choice([1, 2, 2, 3, 4, 8, 14])))
        k = (
            r.choice([13, 14, 14, 14, 15, 16]),
            sel ^ perturb(),
            ctrl ^ r.choice([0, 0, perturb()]),
            r.choice([1, 3, 4, 4, 4, 5]),
            r.choice([1, 1, 1, 2, 0]),
        )
        yield k, build(*k)
