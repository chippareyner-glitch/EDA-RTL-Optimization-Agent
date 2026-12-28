"""Combine the quotient low bit with the keep enable after the last iteration."""

from random import Random
from itertools import product
from idlephase8 import build as idle

CASE = 8
HYPOTHESIS = (
    "装载和前七步都把商的最低位置零，末拍之前旧最低位为零。利用这个不变量共享商和余数的末拍使能。"
)
GUARD = "末拍和保持拍共用 stay。末拍旧最低位必为零，保持拍试减进位为零，复位后未知除数不能污染输出。"
WIN = "沿移位寄存器检查各阶段的固定位，合并末拍与保持拍，再用归纳证明核对连续两拍。"
MISS = "移除独立保持译码后，公共使能负载增加，保留独立的最低位更新。"


def build(style, top, mode, seq, valid, keep, ctrl):
    s = idle(seq, mode, 0, ctrl, valid, keep | 4, 1)
    assert s.count("hold") == 2
    s = s.replace("    wire hold = ~(rst | tag | initiate);\n", "")
    v = [
        "(finish & CO) | (stay & SR[0])",
        "stay & (CO | SR[0])",
        "stay & (last ? CO : SR[0])",
        "stay & (finish ? CO : SR[0])",
        "(finish & CO) | (stay & ~last & SR[0])",
        "stay & ((tag & CO) | SR[0])",
        "stay & (SR[0] | (finish & CO))",
        "(stay & SR[0]) | (CO & finish)",
    ][style]
    upper = ["r[7] & ~(finish & CO)", "r[7] & ~CO", "r[7] & ~(last & CO)", "~(CO | ~r[7])"][top]
    s = s.replace("r[7] & ~(finish & CO)", upper)
    s = s.replace(
        "        SR[0] <= (finish & CO) | (hold & SR[0]);",
        f"""        // Loading and all seven shifts clear bit zero before the last step.
        // During a stall the remainder is already reduced and CO is zero.
        SR[0] <= {v};""",
    )
    return s


def generate():
    for st, t, m in product(range(8), range(4), [1, 2, 3, 4]):
        p = [st, t, m, 0, 1, 4, 0]
        yield p, build(*p)
    r = Random(1281)
    for _ in range(144):
        p = [
            r.randrange(8),
            r.randrange(4),
            r.choice([3, 3, 3, 1, 2, 4]),
            r.randrange(2),
            r.randrange(3),
            r.choice([4, 4, 4, 12, 7, 15]),
            r.randrange(2),
        ]
        yield p, build(*p)
