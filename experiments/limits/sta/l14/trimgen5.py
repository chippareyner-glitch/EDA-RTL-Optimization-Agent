"""Tune the carry and half sum jointly after reversing the ninth output."""

from invertbank5 import build as polar, GUARD
from random import Random

CASE = 5
OBSERVED = "取消对 g[6] 正极性的强制保留，两流程平均再省 0.532 µm²。"
HYPOTHESIS = (
    "第 8 位取反后两个流程都等第 7 位。独立改变低位生成项是否需要保留、半和与第 7 位传播的门型。"
)
WIN = "在极性变换后重新跟踪临界和位，避免强制保留每个生成项。"
MISS = "移除部分生成项改变了第 7 位的关键路径，保留原分组。"


def build(data, pos, neg, mask, gate):
    s = polar(data, 0, 0, 0)
    a = s.index("    (* keep *) wire [5:0] tap_g")
    b = s.index("    wire [7:0] np")
    t = ""
    for key, bits in (("g", pos), ("ng", neg)):
        if not bits:
            continue
        use = ", ".join(f"{key}[{i}]" for i in range(7, -1, -1) if bits >> i & 1)
        t += f"    (* keep *) wire [{bits.bit_count()-1}:0] tap_{key} = {{{use}}};\n"
    s = s[:a] + t + s[b:]
    if mask:
        s = s.replace(
            "    wire [7:0] half_sum = p ^ g;",
            f"""    localparam [7:0] USE_AND = 8'd{mask};
    wire [7:0] half_sum;
    genvar j;
    for (j=0; j<8; j=j+1) begin : bit_sum
        assign half_sum[j] = USE_AND[j] ? (p[j] & ng[j]) : (p[j] ^ g[j]);
    end""",
        )
    if gate & 1:
        s = s.replace("raw_p[6] & c[6]", "p[6] & c[6]")
    if gate & 2:
        s = s.replace("p[5] & c[5]", "raw_p[5] & c[5]")
    if gate & 4:
        s = s.replace("(g[6] | (raw_p[6] & c[6]))", "(raw_p[6] & (g[6] | c[6]))")
    return s


def generate():
    for m in range(256):
        if m & 33 == 0 or m.bit_count() <= 3:
            yield [256, 222 & ~m, 33 & ~m, 0, 0], build(256, 222 & ~m, 33 & ~m, 0, 0)
    for m in range(1, 256):
        if m.bit_count() <= 2 or m % 16 == 0:
            yield [256, 222, 33, m, 0], build(256, 222, 33, m, 0)
    r = Random(1452)
    for _ in range(159):
        m = r.choice([0, 1 << r.randrange(8), r.randrange(256)])
        p = [
            r.choice([256, 256, 256, 384, 768]),
            222 & ~m,
            33 & ~m,
            r.choice([0, 0, 0, r.randrange(256)]),
            r.randrange(8),
        ]
        yield p, build(*p)
