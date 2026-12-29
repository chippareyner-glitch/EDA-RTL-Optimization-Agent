"""Mix arithmetic majority and priority mux at equality-sensitive compare bits."""

from random import Random
from run13 import parent

CASE = 3
HYPOTHESIS = (
    "将加法器逐位多数式迁移到三段幅值比较。用 A、反向 B 与低位判决的多数函数替代部分优先选择。"
)
GUARD = "相等时延续上一位严格比较，三段起点的覆盖规则保持不变，幅值为零时仍按原题处理符号。"
WIN = "比较器内可用多数函数分散异或的扇出，先检查各分段边界。"
MISS = "比较器已复用算术传播条件，另行合成多数函数未得到净收益。"


def build(mask, style):
    s = parent(3)
    where = "        else assign gt[i+1] = differ ? decision : gt[i];"
    v = [
        "(A[i] & ~B[i]) | ((A[i] | ~B[i]) & gt[i])",
        "(A[i] | ~B[i]) & ((A[i] & ~B[i]) | gt[i])",
        "(decision & differ) | (gt[i] & (A[i] | ~B[i]))",
        "(A[i] & ~B[i]) | (~differ & gt[i])",
    ][style]
    s = s.replace(
        "        wire decision =",
        f"        localparam [30:0] MAJ = 31'h{mask:08x};\n        wire decision =",
    )
    return s.replace(where, f"        else if (MAJ[i%31]) assign gt[i+1] = {v};\n" + where)


def generate():
    for style in range(4):
        for m in [1 << i for i in range(31) if i not in (8, 20)] + [
            255,
            0xFFF00,
            0x7FF00000,
            0x55555555,
            0x2AAAAAAA,
            0x7FFFFFFF,
        ]:
            yield [m, style], build(m, style)
    r = Random(1313)
    for _ in range(122):
        m = sum(1 << j for j in r.sample(range(31), r.randrange(2, 7)))
        p = [m, r.randrange(4)]
        yield p, build(*p)
