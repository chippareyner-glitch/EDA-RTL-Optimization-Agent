"""Rebalance carry correction independently from the first-stage adder."""

from random import Random
from local7 import build as small

CASE = 7
HYPOTHESIS = "关键路径已移动到块内加一。改变加一前缀的分组及寄存器分配，观察两种映射的关键路径差异。"
GUARD = "修正的输入是前一块的寄存进位。最后一块可能产生额外一位，须保留尾进位和无效拍输出保持。"
WIN = "在优化局部加法后重新定位关键路径，按修正级的实测结果选择分段。"
MISS = "保持原来的修正位置，记录两条综合流程各自的关键路径。"


def build(boundary, span, mask, reg, first, split, keep, form):
    s = small(boundary, span, 1, mask, 2, 0, 3, reg, 16)
    import re

    def replace(m):
        end = 9 if "inc8 =" in m[0] else 8
        body = ""
        for i in range(end):
            start = first if i > first else 0
            seed = f"inc{start}" if start else "cin"
            expr = f"{seed} & (&r2[{i-1}:{start}])" if i else "cin"
            if i == first:
                attr = "(* keep *) " if keep & 1 else ""
                body += f"            {attr}wire all{i} = (&r2[{i-1}:0]);\n"
                expr = f"all{i} & cin"
            if i > first and split >> i & 1:
                expr = f"cin & (&r2[{i-1}:0])"
            attr = "(* keep *) " if i == first and keep & 2 else ""
            body += f"            {attr}wire inc{i} = {expr};\n"
        for i in range(8):
            expr = f"r2[{i}] ^ inc{i}"
            if i < 7 and form >> i & 1:
                expr = f"(r2[{i}] | inc{i}) & ~inc{i+1}"
            body += f"            assign corrected[{i}] = {expr};\n"
        if end == 9:
            body += "            assign corrected[8] = r2[8] | inc8;\n"
        return body

    s, n = re.subn(r"            wire inc0 = cin;.*?(?=            always @)", replace, s, flags=re.S)
    assert n == 7
    return s


def generate():
    r = Random(973)
    for _ in range(248):
        k = tuple(
            r.choice(q)
            for q in (
                [5, 7, 7, 7],
                [3, 3, 3, 4],
                [110, 110, 110, 78, 46, 94, 106, 102],
                [7, 15, 15, 15, 23, 31],
                [2, 3, 3, 3, 4, 5],
                [0, 0, 0, 128, 64, 192, 224],
                [1, 1, 1, 0, 3],
                [0, 0, 0, 0, 7, 112, r.randrange(128)],
            )
        )
        yield k, build(*k)
