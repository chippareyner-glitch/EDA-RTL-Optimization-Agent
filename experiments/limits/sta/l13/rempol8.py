"""Choose per-bit polarity for the shifted remainder with unequal input cones."""

from random import Random
from lowctrl8 import build as tail
import re

CASE = 8
HYPOTHESIS = (
    "两条流程都在选择信号之后等待一次异或，但分别落在 SR[11] 与 SR[14]。逐位选择余数寄存器极性。"
)
GUARD = "保持逻辑 SR 暴露给原输出及归纳证明，每一位读写使用相同掩码。同步复位时物理寄存值也相应翻转。"
WIN = "写回路径以异或结束时，同时评估相邻位寄存极性和两条流程的反相代价。"
MISS = "改变余数极性会影响前一拍试减，保留原有存储极性。"


def build(mask):
    s = tail(2, 0, 0, 0, 1)
    s = s.replace(
        "    reg [15:0] SR;",
        f"""    reg [15:0] shift_q;
    wire [15:0] SR = shift_q ^ 16'h{mask:04x};""",
    )

    def flip(m):
        hi = int(m[1])
        lo = int(m[2] or hi)
        n = hi - lo + 1
        x = (mask >> lo) & ((1 << n) - 1)
        rhs = m[3]
        if x:
            rhs = f"~({rhs})" if x == (1 << n) - 1 else f"({rhs}) ^ {n}'d{x}"
        sub = f"{hi}:{lo}" if lo != hi else str(hi)
        return f"shift_q[{sub}] <= {rhs};"

    return re.sub(r"SR\[(\d+)(?::(\d+))?\] <= ([^;]*);", flip, s)


def generate():
    for m in range(1, 256):
        yield [m << 8], build(m << 8)
    r = Random(1318)
    for m in [1, 2, 3, 4, 8, 16, 32, 64, 128, 255] + [r.randrange(256) for i in range(40)]:
        yield [m], build(m)
