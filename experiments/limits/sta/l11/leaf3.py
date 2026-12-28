"""Shift zero detection depth from late bits into earlier groups."""

from random import Random
from run11 import parent

CASE = 3
HYPOTHESIS = "将幅值的后若干位分成两部分归约，让迟到的叶子更靠近最终判决，不再复制异或。"
GUARD = "所有幅值位必须且只需检查一次。相同符号时符号输出不做零抑制，低位宽要覆盖全部幅值。"
WIN = "优先把迟到和位放在较短的归约路径，不引入新的算术。"
MISS = "仅调整归约树没有跨过映射器的局部最优，转向进位器本身。"


def build(mask, attr, mode, flip):
    s = parent(3)
    k = lambda i: "(* keep *) " if attr >> i & 1 else ""
    a = s.index("    wire keep_sign =")
    b = s.index("    assign c =", a)
    expr = [
        "same | early | late",
        "(early | same) | late",
        "~(~same & ~early & ~late)",
        "(late | early) | same",
    ][mode]
    op = "~|" if flip else "|"
    body = f"""    localparam [M-1:0] LATE = 31'h{mask:08x};
    {k(0)}wire low_tree = {op}(mag & ~LATE);
    {k(1)}wire high_tree = {op}(mag & LATE);
    wire early = {"~" if flip else ""}low_tree;
    wire late = {"~" if flip else ""}high_tree;
    {k(2)}wire keep_sign = {expr};
"""
    return s[:a] + body + s[b:]


def generate():
    r = Random(113)
    for i in range(16, 31):
        for m in [1 << i, (1 << 31) - (1 << i)]:
            for a in [1, 2, 3]:
                p = (m, a, 1, 0)
                yield p, build(*p)
    for _ in range(212):
        m = sum(1 << i for i in r.sample(range(15, 31), r.randint(1, 9))) | r.choice(
            [0, 1 << 22, 1 << 28, (1 << 22) | (1 << 28)]
        )
        p = (m, r.randrange(8), r.randrange(4), r.randrange(2))
        yield p, build(*p)
