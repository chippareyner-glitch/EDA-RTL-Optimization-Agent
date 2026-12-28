"""Let each output row choose its own pairing of decoded shift terms."""

from random import Random
from run9 import parent

CASE = 1
HYPOTHESIS = "各输出的共享高位选择负载不同，分别选择四项译码的分组和门控位置。"
GUARD = "每组用 2048 种二值输入穷举。移位量达到数据边界时，余位必须补零。"
WIN = "输出行的最佳组合可能不同，可按扇出生成少数非对称方案。"
MISS = "共享高位译码保持原分组，避免在四个输出行上笛卡尔积展开。"


def build(group, order, keep, reverse):
    s = parent(1)
    a = s.index("    wire l0 =")
    b = s.index("    wire pair =")
    lines = ""
    for i, j in enumerate(group):
        lo = [(2, 1), (0, 1), (0, 2), (3, 1), (3, 2), (3, 0)][j]
        hi = [x for x in range(3, -1, -1) if x not in lo]

        def term(t):
            return f"(in[{i+t}] & d{t})"

        for tag, pair, n in [("l", lo, i + 4), ("h", hi, i)]:
            if order >> n & 1:
                pair = pair[::-1]
            terms = [term(t) for t in pair]
            if tag == "h":
                terms.insert(2 if reverse >> i & 1 else 0, "s")
            attr = "(* keep *) " if keep >> n & 1 else ""
            lines += f"    {attr}wire {tag}{i} = ~({' | '.join(terms)});\n"
    return s[:a] + lines + s[b:]


def generate():
    from itertools import product

    r = Random(919)
    for g in product(range(3), repeat=4):
        k = (list(g), 0, 15, 0)
        yield k, build(*k)
    for _ in range(515):
        group = [r.choice([0, 0, 0, 1, 2, 3, 4, 5]) for i in range(4)]
        k = (
            group,
            r.choice([0, 0, r.randrange(256)]),
            r.choice([0, 15, 15, 15, 15, 15, 255, r.randrange(16)]),
            r.choice([0, 0, r.randrange(16)]),
        )
        yield k, build(*k)
