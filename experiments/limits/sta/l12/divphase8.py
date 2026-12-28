"""Pick storage polarity at the boundary between input negation and trial subtract."""

from idlephase8 import build as idle

CASE = 8
HYPOTHESIS = "除数只在装载时更新，逐位选择寄存极性，尝试在输入取负、保持选择和试减之间共享反相。"
GUARD = "只在寄存器两侧使用相同异或掩码，保持逻辑除数供形式验证观察，复位后的未知除数不变。"
WIN = "在两个逻辑锥之间搜索寄存极性，用完整两条流程确认反相器是否被消除。"
MISS = "存储极性改变后，反相代价被转移至另一个逻辑锥，保留逻辑负除数直接存储。"


def build(mask, swap):
    s = idle(0, 3, 0, 1, 1, 4, 1)
    s = s.replace(
        "    reg [7:0] NEG_DIVISOR;",
        f"""    localparam [7:0] POLARITY = 8'h{mask:02x};
    reg [7:0] divisor_q;
    wire [7:0] NEG_DIVISOR = divisor_q ^ POLARITY;""",
    )
    old = "if (initiate) NEG_DIVISOR <= conditional_neg(divisor, ~(sign & divisor[7]));"
    v = "conditional_neg(divisor, ~(sign & divisor[7]))"
    expr = (
        f"divisor_q <= (initiate ? {v} : NEG_DIVISOR) ^ POLARITY;"
        if swap
        else f"if (initiate) divisor_q <= {v} ^ POLARITY;"
    )
    return s.replace(old, expr)


def generate():
    for mask in range(1, 256):
        for swap in range(1 + (mask.bit_count() in (1, 7, 8))):
            p = [mask, swap]
            yield p, build(*p)
