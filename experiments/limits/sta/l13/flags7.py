"""Re-evaluate the sum-only carry correction after optimizing the bit adders."""

from run13 import parent

CASE = 7
HYPOTHESIS = "八位局部和的多数函数改变后，重新判断哪些分块需要单独寄存传播标志。"
GUARD = (
    "八位和最多 510，低八位全一当且仅当和为 255。只在完整块上使用该性质，保留所有流水级与输出使能。"
)
WIN = "算术级缩短后，重新评估相邻流水级恢复标志的代价。"
MISS = "在目前的 415 ps 局部和下，重建更多传播位仍会拖慢后一级。"


def build(flags, mask):
    s = parent(7)
    for j in range(1, 7):
        a = s.index("            reg [7:0] r2, r3;", s.index(f"begin : chunk{j}"))
        a = s.index("\n", a) + 1
        b = s.index(
            "            (* keep *) wire block_g =" if j in (4, 6) else "            wire cout =", a
        )
        k = "(* keep *) " if mask >> (j - 1) & 1 else ""
        new = (
            """            reg propagate;
            always @(posedge clk) propagate <= &p;
"""
            if flags >> (j - 1) & 1
            else f"            {k}wire propagate = &r1[7:0];\n"
        )
        s = s[:a] + new + s[b:]
    return s


def generate():
    for flags in range(64):
        for mask in [0, 63, 48, 32]:
            if flags == 15 and mask == 63:
                continue
            yield [flags, mask], build(flags, mask)
