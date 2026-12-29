"""Select the physical polarity of data and control flops independently."""

from run14 import parent
from itertools import product
from random import Random

CASE = 5
OBSERVED = "只反转第 8 位的物理极性，两个流程分别由 539、529 ps 降至 528、518 ps。"
HYPOTHESIS = (
    "把输出反相存储迁移到累加器。第 2 到 4 位数据输出到生成、传播两路的时序敏感，优先翻转该段。"
)
GUARD = (
    "异步复位与各位极性同步翻转。所有算术、保持和观察端口都使用解码后的数值，不能仅验证脉冲有效拍。"
)
WIN = "反馈路径读写都敏感，逐位测试异步置一与清零影响。"
MISS = "输出反相在加法器的保持门上有效，累加器的读回与状态逻辑会产生额外反相器。"


def build(data, ctrl, tap, mode):
    s = parent(5).replace("output reg [9:0]", "output wire [9:0]")
    s = s.replace(
        "    reg [2:0] state;",
        f"""    localparam [9:0] DATA_INV = 10'd{data};
    localparam [2:0] STATE_INV = 3'd{ctrl};
    reg [9:0] stored;
    reg [2:0] phase;
    wire [2:0] state = phase ^ STATE_INV;
    assign data_out = stored ^ DATA_INV;""",
    )
    s = s.replace("state <= 3'd0;", "phase <= STATE_INV;").replace(
        "state <= {", "phase <= STATE_INV ^ {"
    )
    s = s.replace("data_out <= 0;", "stored <= DATA_INV;").replace(
        "data_out <= total;", "stored <= total ^ DATA_INV;"
    )
    for i, n in enumerate(["[9:0] total", "[7:0] low", "co", "[2:0] state"]):
        if tap >> i & 1:
            s = s.replace("wire " + n + " =", "(* keep *) wire " + n + " =")
    if mode & 1:
        s = s.replace("co & prev[8]", "co & data_out[8]")
    if mode & 2:
        s = s.replace("more | ~go", "more | (tail & ~valid_in)")
    return s


def generate():
    for d, c in product(
        [
            0,
            4,
            8,
            16,
            12,
            24,
            28,
            31,
            124,
            128,
            224,
            255,
            256,
            512,
            768,
            1023,
            1020,
            341,
            682,
            1,
            2,
            32,
            64,
        ],
        range(8),
    ):
        p = [d, c, 0, 0]
        yield p, build(*p)
    r = Random(145)
    for _ in range(145):
        p = [
            r.choice([0, 0, 28, r.randrange(1024)]),
            r.choice([0, 0, r.randrange(8)]),
            r.randrange(16),
            r.randrange(4),
        ]
        yield p, build(*p)
