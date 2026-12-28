"""Split the priority comparison and predict a suffix of the sum-zero flag."""

from random import Random
from run10 import parent

CASE = 3
HYPOTHESIS = "把幅值比较拆成三段并行，最高不相等段决定符号，晚到的和位用相邻位预测零值。"
GUARD = "仅异号时比较影响输出，比较相等取第二符号。零预测只对模加为零的情形成立，保留参数回退。"
WIN = "减少优先选择链后，应联合复查分段边界和归零路径。"
MISS = "分组归约开销抵消比较加速，转向减少逐位异或。"


def build(a, b, mask, gate, cut, side, hold, mode):
    s = parent(3)
    start = s.index("    // A high group")
    last = s.index("    // With equal signs")
    pref = s[:start]
    keep = lambda i: "(* keep *) " if hold >> i & 1 else ""
    src = "x" if side & 1 else "p"
    body = f"""    // The topmost unequal group supplies the comparison. Equal signs
    // make the comparison unobservable, so p can stand in for x.
    localparam L = M>{a+b} ? M-{a+b} : 1;
    localparam H = M>{a+b} ? M-{b} : 1;
    wire [M:0] gt;
    assign gt[0] = 0;
    for (i=0; i<M; i=i+1) begin : compare
        localparam [30:0] PICK = 31'h{mask:08x};
        localparam [30:0] MASK = 31'h{gate:08x};
        wire decision = PICK[i % 31] ? A[i] : ~B[i];
        wire differ = MASK[i % 31] ? x[i] : p[i];
        if (i==L || i==H) assign gt[i+1] = decision;
        else assign gt[i+1] = differ ? decision : gt[i];
    end
    {keep(0)}wire hi = |({src} >> H);
    {keep(1)}wire mid = |(({src} << (M-H)) >> (L+M-H));
    {keep(2)}wire above = |({src} >> L);
"""
    expr = [
        "hi ? gt[M] : mid ? gt[H] : gt[L]",
        "above ? (hi ? gt[M] : gt[H]) : gt[L]",
        "(hi & gt[M]) | (~hi & mid & gt[H]) | (~above & gt[L])",
    ][mode]
    s = pref + body + f"    wire greater = {expr};\n" + s[last:]
    if cut:
        source = ["(A | B)", "(x | B)", "(p | A)", "(x | A)"][side >> 1]
        s = s.replace(
            "    wire keep_sign = same | (|mag);",
            f"""    // Assuming all lower sum bits zero, the incoming carry at bit i
    // equals A[i-1] | B[i-1]. Test the first violation independently.
    localparam EARLY = M>{cut} ? M-{cut} : 1;
    wire [M-1:0] test_hi = x ^ ({source} << 1);
    {keep(3)}wire nz = |(mag << (M-EARLY));
    wire keep_sign = same | nz | (|(test_hi >> EARLY));""",
        )
    return s


def generate():
    rng = Random(1003)
    for a in range(7, 14):
        for b in range(7, 15):
            for mode in [0, 1]:
                k = (a, b, 0x2C8CC, 0x40400040, 0, 0, 0, mode)
                yield k, build(*k)
    for _ in range(260):
        k = tuple(
            rng.choice(v)
            for v in (
                range(7, 13),
                range(8, 15),
                [0x2C8CC, 0xCCCC, 0x2C8CC, 0, 0x55555555],
                [0x40400040, 0, 0, 0x44440000],
                [0, 0, 0, 2, 4, 5, 7, 8],
                range(8),
                range(16),
                range(3),
            )
        )
        yield k, build(*k)
