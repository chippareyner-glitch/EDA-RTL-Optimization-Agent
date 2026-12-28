"""Use idle as a don't-care in the feedback controlled by the load signal."""

from itertools import product
from random import Random
from tailbit8 import build as terminal

CASE = 8
HYPOTHESIS = "单独装载第一步时，反馈方程可在零码输出零。按两个有效序列重写反馈，并用新忙状态合并保持与末拍译码。"
GUARD = "首步只由装载产生，非零码必须依序走完七次移位。末拍不能重装，复位同时屏蔽反馈和请求。"
WIN = "把独立的装载项从反馈真值表中移出，用有限状态枚举核对，再联调末拍译码。"
MISS = "更少的反馈输入没有转化为更高得分，保留已验证的三位反馈和末拍保持。"


def build(seq, form, reset, hold, term, keep):
    s = terminal(0, 1, 1, seq, 1, 4, 0)
    a, b = [("phase[0]", "phase[1]"), ("phase[1]", "phase[0]")][seq]
    fb = [
        f"({a} & ~phase[2]) | (~{a} & phase[2] & {b})",
        f"{a} ? ~phase[2] : (phase[2] & {b})",
        f"phase[2] ? ({b} & ~{a}) : {a}",
        f"({a} | {b}) & ({a} ^ phase[2])",
        f"({a} | phase[2]) & (~phase[2] | ({b} & ~{a}))",
    ][form]
    k = lambda i: "(* keep *) " if keep >> i & 1 else ""

    def sub(name, expr):
        nonlocal s
        j = s.index(name + " = ") + len(name) + 3
        s = s[:j] + expr + s[s.index(";", j) :]

    sub("wire feedback", fb)
    s = s.replace("wire feedback =", k(0) + "wire feedback =")
    if hold:
        s = s.replace(
            "    wire finish = ~rst & last;", f"    {k(1)}wire next_busy = initiate | advance;"
        )
        s = s.replace("tag <= initiate | advance;", "tag <= next_busy;")
        sub(
            "wire stay",
            ["", "~(rst | next_busy)", "~rst & ~(moving | load)", "~(rst | initiate | moving)"][hold],
        )
        s = s.replace(
            "    // r < 2",
            "    "
            + k(2)
            + "wire finish = "
            + ["~rst & last", "stay & tag", "tag & ~advance & ~rst"][term]
            + ";\n    // r < 2",
        )
        # Declare the advance wire before its first use.
        pos = s.index("    (* keep *) wire advance")
        end = s.index("\n", pos) + 1
        line = s[pos:end]
        s = s[:pos] + s[end:]
        s = s.replace("    " + k(1) + "wire next_busy", line + "    " + k(1) + "wire next_busy")
    low = [
        "initiate | (~rst & feedback)",
        "~rst & (load | feedback)",
        "initiate | (advance & feedback)",
    ][reset]
    return s.replace("initiate | (advance & feedback);", low + ";")


def generate():
    for seq, form, reset, hold in product(range(2), range(5), range(3), range(4)):
        p = [seq, form, reset, hold, int(hold > 0), 0]
        yield p, build(*p)
    r = Random(1282)
    for _ in range(132):
        p = [
            r.randrange(2),
            r.randrange(5),
            r.randrange(3),
            r.randrange(1, 4),
            r.randrange(3),
            r.randrange(8),
        ]
        yield p, build(*p)
