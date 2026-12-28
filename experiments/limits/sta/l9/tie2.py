"""Move round-to-nearest tie breaking entirely off the increment carry."""

from random import Random
from overlap2 import build as base

CASE = 2
HYPOTHESIS = "最低位是零时单独处理最近偶数的半值，最低位是一时第一进位可以绕开判平局逻辑。"
GUARD = "非法模式仍输出全 X，精确零与符号取原版语义，检查半值进位和最高位溢出。"
WIN = "拆开末位取舍与宽进位，在分组边界复用早到条件。"
MISS = "已有最低位分离足够，控制等价式不应持续占用搜索预算。"


def build(a, b, cut, ctrl, mode, kind, keep, lo):
    s = base(a, b, ctrl, 0, 7, cut, lo, 10, 2)
    guard = ["m2 | m1 | s", "s | m2 | m1", "~(~s & ~m1 & ~m2)", "(m1 | s) | m2"][kind]
    carry = "x[0] & advance"
    expr = [
        "advance ? (~x[0] & non_tie) : x[0]",
        "x[0] ? ~advance : (advance & non_tie)",
        "(advance & non_tie & ~x[0]) | (x[0] & ~advance)",
        "((advance & non_tie) | x[0]) & ~first",
        "(x[0] | advance) & (non_tie | x[0]) & ~first",
        "(x[0] ^ advance) & (x[0] | non_tie)",
    ][mode]
    attr = lambda i: "(* keep *) " if keep >> i & 1 else ""
    pos = s.index("        assign y[0]")
    stop = s.index("        wire c1", pos)
    code = f"""        {attr(0)}wire non_tie = {guard};
        {attr(1)}wire first = {carry};
        assign y[0] = {expr};
"""
    return s[:pos] + code + s[stop:]


def generate():
    from itertools import product

    for mode, kind, keep in product(range(6), range(4), range(4)):
        k = (8, 15, 6, 0, mode, kind, keep, 1)
        yield k, build(*k)
    r = Random(921)
    for _ in range(305):
        k = tuple(
            r.choice(q)
            for q in (
                [7, 8, 8, 8, 9],
                [14, 15, 15, 15, 16, 17],
                [4, 5, 6, 6, 6],
                [0, 0, 0, 2, 5, 7],
                range(6),
                range(4),
                range(4),
                [1, 1, 1, 0],
            )
        )
        yield k, build(*k)
