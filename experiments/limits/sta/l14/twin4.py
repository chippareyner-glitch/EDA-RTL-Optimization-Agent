"""Share the unequal-bit decision between the strict and non-strict carries."""

from run14 import parent
from itertools import product

CASE = 4
OBSERVED = "严格比较与试减共用不等信号的代价在九级中重复，面积和延时都回退。"
HYPOTHESIS = (
    "每级同时需要严格大于和大于等于。两条进位链的复位值不同，但都能用同一组逐位不等信号选择进位。"
)
GUARD = "九级的高位溢出单独处理。比较进位从 0 起，试减进位从 1 起，仅在两位不等时才允许共用判定值。"
WIN = "只在获益的位置共用比较选择线，并单独测试跨级扇出。"
MISS = "共用比较选择线也增加差值端的选择器，逐位翻转仍更适合连续九级。"


def build(mask, mux, pick, stages):
    head, *chunks = parent(4).split("    begin : stage")
    for j, s in enumerate(chunks):
        n = 8 - j
        if not stages >> n & 1:
            continue
        s = s.replace(
            "wire [7:0] delta;",
            f"""wire [7:0] delta, diff;
        wire [7:0] neq = x ^ B;
        localparam [7:0] DUAL = 8'd{mask};
        localparam [7:0] SELECT = 8'd{mux};""",
        )
        a = s.index("            assign c[i+1]")
        b = s.index("        end", a)
        q = ["x[i]", "bn[i]"][pick]
        s = s[:a] + f"""            assign c[i+1] = DUAL[i] ? (neq[i] ? {q} : c[i]) :
                                           (delta[i] ? x[i] : bn[i]);
            assign d[i+1] = neq[i] ? x[i] : d[i];
            assign diff[i] = neq[i] ~^ c[i];
""" + s[b:]
        s = s.replace(
            "x ^ ({8{take}} & delta)",
            f"(SELECT & (take ? diff : x)) | (~SELECT & (x ^ ({{8{{take}}}} & delta)))",
        )
        chunks[j] = s
    return "    begin : stage".join([head] + chunks)


def generate():
    for mask, mode, pick in product(
        [1, 2, 4, 8, 16, 3, 7, 15, 31, 30, 14, 28, 127, 21, 10], range(3), range(2)
    ):
        p = [mask, [0, mask, mask * 2][mode], pick, 511]
        yield p, build(*p)
