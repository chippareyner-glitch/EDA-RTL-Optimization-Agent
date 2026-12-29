"""Flip only selected bit columns at the first pipeline boundary."""

from flags7 import build as flags
from random import Random

CASE = 7
HYPOTHESIS = (
    "两条流程均从局部第 1 位到第 6 位和，以异或结束。只改变相同位列的寄存极性，争取用更快的同或门。"
)
GUARD = "寄存前后使用相同的九位掩码，相邻拍读取原始和与进位。保留输出寄存器的异步复位与有效脉冲。"
WIN = "按列选择跨拍极性，需同时复测第二拍传播条件和修正使能。"
MISS = "同或门的局部时延优势受后一级反相代价制约，保留原极性。"


def build(mask, hold, block):
    s = flags(15, hold)
    for j in range(8):
        if not (block >> j & 1):
            continue
        a = s.index("            reg [8:0] r1;", s.index(f"begin : chunk{j}"))
        b = s.index("            assign final_sum", a)
        c = (
            s[a:b]
            .replace(
                "reg [8:0] r1;",
                f"""localparam [8:0] FLIP = 9'h{mask:03x};
            reg [8:0] sum_q;
            wire [8:0] r1 = sum_q ^ FLIP;""",
            )
            .replace("r1 <= sum;", "sum_q <= sum ^ FLIP;")
        )
        s = s[:a] + c + s[b:]
    return s


def generate():
    for v in [64, 32, 96, 192, 128, 2, 66, 65, 68, 72, 80, 320, 224, 1, 4, 8, 16, 256, 511]:
        for hold in (32, 48):
            for block in (1, 255, 31, 224):
                p = [v, hold, block]
                yield p, build(*p)
    r = Random(137)
    for _ in range(61):
        p = [r.randrange(512) | 64, 32, 255]
        yield p, build(*p)
