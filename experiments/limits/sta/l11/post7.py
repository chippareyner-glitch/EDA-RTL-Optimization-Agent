"""Decouple the final two blocks' carry corrections from the earlier blocks."""

from random import Random
from run11 import parent

CASE = 7
HYPOTHESIS = "保留前五个块的提前修正。对最后两个块单独选择加一的分组，尝试将低位全一信号提前寄存。"
GUARD = "寄存的全一标志与第二级原始和同步，最后一块仍须输出第 65 位。没有新的使能或气泡假设。"
WIN = "最后两个块与前面各块的余量不同，可以独立调节加一分界。"
MISS = "增加全一寄存器不能解除前级瓶颈，保留原来最后两个块的修正。"


def build(split, regs, keep, mark, terminal):
    s = parent(7)
    for j, n in enumerate(split):
        i = j + 6
        a = s.index("            wire inc0 =", s.index(f"begin : chunk{i}"))
        b = s.index("            assign corrected[0]", a)
        k = lambda bit: "(* keep *) " if keep >> bit & 1 else ""
        if regs >> j & 1:
            body = f"            reg enable_hi;\n            always @(posedge clk) enable_hi <= &r1[{n-1}:0];\n"
        else:
            body = f"            {k(j)}wire enable_hi = &r2[{n-1}:0];\n"
        for t in range(8 + j):
            if t == 0:
                expr = "cin"
            elif t == n:
                expr = "enable_hi & cin"
            elif t < n or mark >> t & 1:
                expr = f"cin & (&r2[{t-1}:0])"
            else:
                expr = f"inc{n} & (&r2[{t-1}:{n}])"
            if t == 8 and terminal:
                body += f"            {k(4)}wire high_prop = &r2[7:{n}];\n"
                expr = f"high_prop & inc{n}"
            attr = k(j + 2) if t == n else ""
            body += f"            {attr}wire inc{t} = {expr};\n"
        s = s[:a] + body + s[b:]
    return s


def generate():
    for i in range(2, 7):
        for j in range(2, 7):
            for regs in range(4):
                p = ([i, j], regs, 19, 0, 1)
                yield p, build(*p)
    r = Random(117)
    for _ in range(84):
        p = (
            [r.randrange(2, 7), r.randrange(2, 7)],
            r.choice([0, 0, 1, 2, 3]),
            r.randrange(32),
            r.choice([0, 0, r.randrange(512)]),
            r.randrange(2),
        )
        yield p, build(*p)
