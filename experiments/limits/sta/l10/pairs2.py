"""Polarity and fanout of adjacent increment taps, in pairs and triples."""

from random import Random
from run10 import parent

CASE = 2
HYPOTHESIS = "按位对或三位组共享进位反相输出，把异或分解成与下一进位共用的门。"
GUARD = "借用下一进位仅适用于加一，最高位无后继，保留非法模式和参数语义。"
WIN = "记录实际有效的相邻和位与进位极性，围绕有效组重测。"
MISS = "拆分异或易打断映射器对快速进位的合并，保留原来三位窗口。"


def build(reuse, invert, hold, step, expand, form):
    s = parent(2)
    for i in range(2, 24):
        t = f"wire c{i} = "
        start = s.index(t)
        end = s.index(";", start)
        rhs = s[start + len(t) : end]
        if step >> i & 1:
            rhs = f"x[{i-1}] & c{i-1}"
        if expand >> i & 1:
            rhs = f"first & (&x[{i-1}:1])"
        k = "(* keep *) " if hold >> i & 1 else ""
        if invert >> i & 1:
            text = f"{k}wire n{i} = ~({rhs});\n        wire c{i} = ~n{i}"
        else:
            text = f"{k}{t}{rhs}"
        s = s[:start] + text + s[end:]
    for i in range(1, 23):
        t = f"assign y[{i}] = "
        start = s.index(t) + len(t)
        end = s.index(";", start)
        x = f"x[{i}]"
        v = f"c{i}"
        p = f"c{i+1}"
        expr = f"{x} ^ {v}"
        if reuse >> i & 1:
            expr = [
                f"({x} | {v}) & ~{p}",
                f"~((~{x} & ~{v}) | {p})",
                f"({v} & ~{x}) | ({x} & ~{p})",
                f"({x} | {v}) ^ {p}",
            ][form]
        s = s[:start] + expr + s[end:]
    return s


def generate():
    r = Random(1002)
    for i in range(1, 23):
        for n in [1, 2, 3, 4]:
            if n + i > 23:
                continue
            span = ((1 << n) - 1) << i
            for ctrl in [0, 1, 2]:
                k = (
                    57344 | span,
                    (span << 1) if ctrl == 1 else 0,
                    (span << 1) if ctrl < 2 else 0,
                    (span << 1) if ctrl == 2 else 0,
                    0,
                    0,
                )
                yield k, build(*k)
    for _ in range(235):
        a = r.randint(1, 20)
        m = ((1 << r.randint(1, min(6, 23 - a))) - 1) << a
        q = sum(1 << i for i in r.sample(range(2, 24), r.randint(1, 4)))
        k = (
            r.choice([57344, 57344 | m, m, 57344 ^ q]),
            r.choice([0, m, q]),
            r.choice([m, q, m << 1, 0]),
            r.choice([0, 0, m, q]),
            r.choice([0, 0, q]),
            r.choice([0, 0, 1, 2, 3]),
        )
        yield k, build(*k)
