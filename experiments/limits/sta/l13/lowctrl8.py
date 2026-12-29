"""Share the last and shift strobes of the trial subtraction with quotient bits."""

from itertools import product
from random import Random
from side8 import build as side

CASE = 8
HYPOTHESIS = (
    "高位写回已经计算了停顿或末拍的试减条件。停顿期间 CO 为零，因此尝试把同一信号接给最低商位。"
)
GUARD = (
    "装载后直到末拍之前商最低位必为零。零除数和复位后未知除数必须产生确定的零进位，保持期不能改商。"
)
WIN = "利用空闲余数界和末拍前固定位简化握手逻辑，保留通过归纳证明的写回分配。"
MISS = "合并商和余数的写回使能增加信号扇出，保留原来的最低商位。"


def build(style, first, aux, bit, keep):
    s = side(4, 0, 0, 3, keep)
    eq = [
        "tail_one | (stay & SR[0])",
        "stay & (CO | SR[0])",
        "tail_one | (tail_zero & SR[0])",
        "(stay & SR[0]) | (CO & last & ~rst)",
        "(finish & CO) | (stay & SR[0])",
    ][style]
    s = s.replace("(finish & CO) | (stay & SR[0])", eq)
    if first:
        s = s.replace("wire shift_one = advance & CO;", "wire shift_one = ~rst & ~last & CO;")
    if aux:
        t = [
            "",
            "(tail_one & sub[0]) | (tail_zero & r[0])",
            "(stay & r[0]) ^ (tail_one & delta[0])",
            "stay & (CO ? sub[0] : r[0])",
        ][aux]
        s = s.replace("(stay & next_r[0]);", t + ";")
    if bit:
        s = s.replace(
            "((shift_one & sub[2]) | (shift_zero & r[2]))",
            [
                "",
                "((CO & (advance & sub[2])) | (shift_zero & r[2]))",
                "((shift_one & sub[2]) | (~CO & (advance & r[2])))",
            ][bit],
        )
    return s


def generate():
    for style, first, aux, keep in product(range(5), range(2), range(4), [1, 5, 17, 21]):
        p = [style, first, aux, 0, keep]
        yield p, build(*p)
    r = Random(1383)
    for _ in range(120):
        p = [
            r.randrange(5),
            r.randrange(2),
            r.randrange(4),
            r.choice([1, 2]),
            r.choice([1, 1, 17, r.randrange(64)]),
        ]
        yield p, build(*p)
