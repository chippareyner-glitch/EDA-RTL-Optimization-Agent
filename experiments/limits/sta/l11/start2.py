"""Let each prefix span decide how early the rounding predicate joins the data."""

from random import Random
from run11 import parent

CASE = 2
HYPOTHESIS = "保留最低位半值判断。用不同的种子独立产生三个区域的进位，让长段传播与舍入决策并行。"
GUARD = (
    "低位为一时，最近偶数和最近远离的首次进位相同。不得将该条件用于最低位本身，非法模式仍要求全 X。"
)
WIN = "隔离低位进位和中高位长前缀，保留有收益的合并位置。"
MISS = "多个前缀的控制扇出抵消并行收益，保留统一首进位。"


def build(cuts, attr, split, ex):
    s = parent(2)
    k = lambda i: "(* keep *) " if attr >> i & 1 else ""
    if split:
        b = s.index("        wire c1 =")
        s = s[:b] + f"        {k(3)}wire seed = advance & (&x[{split-1}:0]);\n" + s[b:]
    for j, i in enumerate([8, 15, split + 1 if split else 2]):
        if j == 2 and i in (8, 15):
            continue
        tag = f"wire c{i} = "
        a = s.index(tag)
        b = s.index(";", a)
        v = s[a + len(tag) : b]
        pre = f"seed & (&x[{i-1}:{split}])" if split else f"first & (&x[{i-1}:1])"
        val = [v, f"advance & (&x[{i-1}:0])", pre, f"first & (&x[{i-1}:1])"][cuts[j]]
        s = s[:a] + k(j) + tag + val + s[b:]
    if ex:
        a = s.index("        assign y[1]")
        for i in range(1, 23):
            tag = f"assign y[{i}] = "
            a = s.index(tag, a) + len(tag)
            b = s.index(";", a)
            v = f"(x[{i}] | c{i}) & ~c{i+1}" if ex >> i & 1 else f"x[{i}] ^ c{i}"
            s = s[:a] + v + s[b:]
    return s


def generate():
    r = Random(112)
    for n in range(0, 8):
        for a in range(4):
            for b in range(4):
                p = ([a, b, 0], 0, n, 0)
                yield p, build(*p)
    for _ in range(194):
        p = (
            [r.randrange(4) for i in range(3)],
            r.randrange(16),
            r.randrange(8),
            r.choice([0, 0, 0, 57344 ^ 1 << r.randint(1, 22)]),
        )
        yield p, build(*p)
