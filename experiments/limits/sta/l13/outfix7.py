"""Choose an increment prefix for the last block after enabling inverted output storage."""

from itertools import product
from random import Random
from opposite7 import build as opposite, GUARD
from outgate7 import build as output

CASE = 7
HYPOTHESIS = (
    "负极性输出后 synth 的关键路径移到最后分块的第 7 位修正，改变高半段加一的分界，重测两种保持控制。"
)
WIN = "改变寄存极性后检查新的最长路径，在新的瓶颈上联调加一分界与使能复用。"
MISS = "修正路径的收益抵不过输出级改动后的映射差异，保留早先的保持方式。"


def build(strobe, n, keep, mask, final, phase):
    s = opposite(1, 1, 0, 0, phase, 0) if strobe else output(1, 2, 0, 0, phase)
    a = s.index("            (* keep *) wire enable_hi", s.index("begin : chunk7"))
    b = s.index("            assign corrected[0]", a)
    k = lambda i: "(* keep *) " if keep >> i & 1 else ""
    body = f"            {k(0)}wire enable_hi = &r2[{n-1}:0];\n"
    for i in range(9):
        if i == 0:
            expr = "cin"
        elif i == n:
            expr = "enable_hi & cin"
        elif i < n or mask >> i & 1:
            expr = f"cin & (&r2[{i-1}:0])"
        elif i == 8 and final == 1:
            body += f"            {k(1)}wire high_prop = &r2[7:{n}];\n"
            expr = f"high_prop & inc{n}"
        elif i == 8 and final == 2:
            expr = "r2[7] & inc7"
        else:
            expr = f"inc{n} & (&r2[{i-1}:{n}])"
        body += f"            {k(2) if i==n else ''}wire inc{i} = {expr};\n"
    s = s[:a] + body + s[b:]
    if final == 2:
        s = s.replace(
            "assign corrected[7] = r2[7] ^ inc7;\n            assign corrected[8]",
            "assign corrected[7] = (r2[7] | inc7) & ~inc8;\n            assign corrected[8]",
        )
    return s


def generate():
    for strobe, n, keep, final in product(range(2), range(2, 7), [0, 1, 3, 5, 7], range(3)):
        p = [strobe, n, keep, 0, final, 32]
        yield p, build(*p)
    r = Random(1370)
    for _ in range(105):
        p = [
            r.randrange(2),
            r.randrange(2, 7),
            r.randrange(8),
            r.randrange(16) * 16,
            r.randrange(3),
            r.choice([32, 48]),
        ]
        yield p, build(*p)
