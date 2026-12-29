"""Probe partial complements of local carry and sum propagates at repeated columns."""

from quiesce7 import build as quiet
from random import Random

CASE = 7
OBSERVED = "局部传播和进位都不额外固定时得分最高。列极性没有新贡献。"
HYPOTHESIS = "八个局部加法块都从第 1 位传播到第 6 位和。只保留关键列的反向传播或反向进位，让综合器重选异或极性。"
GUARD = "局部和与各级进位仍按原公式求出。反向信号仅是已有组合节点的补码，时钟和复位无变化。"
WIN = "从第一位迟到输入向外扩展，逐列比较两种极性，最后还需看修正路径。"
MISS = "为重复列显式保留极性引入的额外单元抵消了局部收益。"


def build(pmask, cmask, pol):
    s = quiet(4, 0, 15, 1)
    tag = "            assign sum = {carry[8], (x ^ y ^ carry[7:0])};"
    t = ""
    for name, m in (("p", pmask), ("carry", cmask)):
        for inv in [False, True]:
            bits = [j for j in range(8) if m >> j & 1 and (pol >> j & 1) == inv]
            if bits:
                v = ", ".join(("~" if inv else "") + f"{name}[{j}]" for j in bits)
                t += f"            (* keep *) wire [{len(bits)-1}:0] {name}_tap{int(inv)} = {{{v}}};\n"
    return s.replace(tag, t + tag)


def generate():
    for j in [2, 4, 6, 8, 16, 32, 64, 128, 66, 68, 70, 96, 192, 194]:
        for m, n in ((j, 0), (0, j), (j, j), (j, 64), (2, j)):
            for p in [0, m | n]:
                yield [m, n, p], build(m, n, p)
    r = Random(1479)
    for _ in range(96):
        p = [
            r.choice([2, 4, 64, 66, 0, r.randrange(256)]),
            r.choice([0, 64, 32, r.randrange(256) & 254]),
            r.randrange(256),
        ]
        yield p, build(*p)
