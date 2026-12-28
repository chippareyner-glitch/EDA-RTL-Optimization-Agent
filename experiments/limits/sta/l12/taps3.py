"""Retune the carry skips independently of the comparison tree."""

import random
from run12 import parent

CASE = 3
HYPOTHESIS = "符号比较树改变后，按进位到达时间移动、增删旁路，寻找不等长分组。"
GUARD = "每段从最高非传播位取 B，全传播才使用实际输入进位，短位宽跳过越界段。"
WIN = "以最近的符号树为基线重排少量旁路，逐点保留面积和延时加权净收益。"
MISS = "当前比较树下，单独改动少量进位旁路没有净收益。"


def build(spans):
    w = sum(k << (3 * i) for i, k in enumerate(spans))
    s = parent(3).replace(
        "if (i >= 3 && (i+1-3) % 4 == 0)",
        f"""// Three bits per endpoint, zero selects a single carry step.
        localparam [92:0] WIDTHS = 93'h{w:x};
        localparam SPAN = WIDTHS[(i%31)*3+:3];
        if (SPAN != 0 && i+1 >= SPAN)""",
    )
    return (
        s.replace("L = i+1-4", "L = i+1-SPAN")
        .replace("[4:0] chain", "[SPAN:0] chain")
        .replace("j<4;", "j<SPAN;")
        .replace("chain[4]", "chain[SPAN]")
    )


def generate():
    base = [4 if i in range(6, 30, 4) else 0 for i in range(30)]
    seen = {tuple(base)}

    def changes():
        for i in range(3, 30):
            for k in [0, *range(2, min(8, i + 1))]:
                yield {i: k}
        for i in range(6, 30, 4):
            for d in (-2, -1, 1, 2):
                for k in range(3, min(i + d + 1, 7)):
                    yield {i: 0, i + d: k}
        r = random.Random(1203)
        for _ in range(192):
            t = base.copy()
            for i in r.sample(range(6, 30, 4), r.randrange(2, 5)):
                j = i + r.choice((-1, 0, 0, 1))
                t[i] = 0
                t[j] = r.randrange(3, min(7, j + 1))
            yield dict(enumerate(t))

    for edits in changes():
        a = base.copy()
        for i, k in edits.items():
            a[i] = k
        if tuple(a) not in seen:
            seen.add(tuple(a))
            yield [a], build(a)
