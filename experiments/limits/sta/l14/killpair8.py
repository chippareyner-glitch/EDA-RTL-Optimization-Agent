"""Force two parallel partial kills in place of a six-bit propagation reduction."""

from residual8 import build as data
from zeroprop8 import GUARD
from itertools import product
from random import Random

CASE = 8
OBSERVED = "并行检测高六位的两组三位阻断，较上一版快 8.5 ps。"
HYPOTHESIS = "高六位全传播是双流程最长路径的共同起点。并行生成两个三位阻断条件，减少后级归约的扇入。"
WIN = "用两侧阻断信号描述全传播，和高段自行进位独立使用，验证关键路径有没有转移。"
MISS = "阻断条件的局部平衡被映射器重排或转移到高段生成，保留已有归约。"


def build(mask, attr, join, base):
    s = data(*[[9, 20, 7, 16, 3], [1, 16, 7, 16, 0], [4, 20, 7, 21, 0], [0, 28, 7, 21, 0]][base])
    k = lambda j: "(* keep *) " if attr >> j & 1 else ""
    lines = ""
    for j in (0, 1):
        terms = " & ".join(f"p[{i+2}]" for i in range(6) if (mask >> i & 1) == j)
        lines += f"    {k(j)}wire kill{j} = ~({terms});\n"
    lines += f"    {k(2)}wire ph = ~(kill0 | kill1);"
    s = s.replace("    (* keep *) wire ph = &p[7:2];", lines)
    e = [
        "(ph & gl) | gh",
        "gh | ~(kill0 | kill1 | ~gl)",
        "(ph | gh) & (gl | gh)",
        "gh | ((gl & ~kill0) & ~kill1)",
    ][join]
    return s.replace("(ph & gl) | gh;", e + ";")


def generate():
    for m in range(1, 32):
        if m.bit_count() != 3:
            continue
        for a, j, b in product([3, 7], [0, 1], [0, 1, 2]):
            p = [m, a, j, b]
            yield p, build(*p)
    r = Random(1486)
    for _ in range(219):
        p = [
            r.randrange(1, 63),
            r.choice([3, 5, 6, 7, r.randrange(8)]),
            r.randrange(4),
            r.randrange(4),
        ]
        yield p, build(*p)
