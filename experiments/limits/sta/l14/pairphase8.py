"""Flip operand columns supplying the middle generate, with full feedback decoding."""

from repack8 import build as fit
from itertools import product
from random import Random
import re

CASE = 8
OBSERVED = "零掩码胜出。两个输入联合反相没有刷新此前得分。"
HYPOTHESIS = "高位与中段共用进位后，两个流程都等第 2、3 位局部生成。改变余数和负除数的列极性，测试触发器输出的反相复用。"
GUARD = (
    "寄存器两侧成对翻转掩码，复位后还原 SR，未装载的除数保持未知。形式比较与外部结果均使用逻辑解码值。"
)
WIN = "两路操作数映射会相互影响，先在关键列上两两配对，再选择跨列扩展。"
MISS = "跨周期极性变化使已共享的中段生成逻辑不再紧凑，保留现有存储方向。"


def build(rem, div):
    s = fit(0, 0, 1, 18, 7, 0)
    if rem:
        s = s.replace(
            "    reg [15:0] SR;",
            f"""    reg [15:0] packed_q;
    wire [15:0] SR = packed_q ^ 16'h{rem:02x}00;""",
        )

        def flip(m):
            neg = int(m[1]) >= 8 and rem >> (int(m[1]) - 8) & 1
            exp = m[3] if not neg else f"~({m[3]})"
            return f"packed_q[{m[1]}{m[2]}] <= {exp};"

        s = re.sub(r"SR\[(\d+)(:\d+|)\] <= ([^;]*);", flip, s)
    if div:
        s = s.replace(
            "    reg [7:0] NEG_DIVISOR;",
            f"""    localparam [7:0] POLARITY = 8'h{div:02x};
    reg [7:0] divisor_q;
    wire [7:0] NEG_DIVISOR = divisor_q ^ POLARITY;""",
        )
        s = s.replace("NEG_DIVISOR <= conditional_neg", "divisor_q <= POLARITY ^ conditional_neg")
    return s


def generate():
    for p in product(
        [0, 4, 8, 12, 16, 20, 24, 28, 32, 36, 64, 68, 96, 128, 192, 224], range(0, 32, 4)
    ):
        yield p, build(*p)
    for i in range(1, 256):
        yield [0, i], build(0, i)
    r = Random(14823)
    for _ in range(115):
        p = [r.choice([0, 4, 8, 12, 28, 64, r.randrange(256)]), r.choice([0, 4, 8, r.randrange(256)])]
        yield p, build(*p)
