"""Adapt conditional negation networks independently to their register loads."""

from random import Random
from run10 import parent

CASE = 8
HYPOTHESIS = (
    "被除数绝对值、取负除数、余数和商的取负逻辑分别接不同负载，独立选择判零前缀和控制注入位置。"
)
GUARD = (
    "输出修正使用实时 sign，输入仅在装载时采样。-128 和零必须模 256 回绕，保持复位、背压与中间输出。"
)
WIN = "各个取负器应按输入来源和输出负载分别调参，保留当前分段。"
MISS = "输出取负不在关键路径上，改动应放在试减或写回上。"


def build(parts, keep, msb):
    s = parent(8)
    a = s.index("    function automatic")
    b = s.index("    wire [7:0] abs_in")
    uses = [
        ("dividend", "sign & dividend[7]", "abs_in"),
        ("divisor", "~(sign & divisor[7])", "neg_d"),
        ("r", "sign & neg_r", "rem_out"),
        ("SR[7:0]", "sign & neg_q", "quo_out"),
    ]
    body = ""
    for i, ((x, en, dest), n) in enumerate(zip(uses, parts)):
        split = n % 8
        style = n // 8
        attr = "(* keep *) " if keep >> i & 1 else ""
        body += f"    wire [7:0] v{i} = {x};\n    {attr}wire neg{i} = {en};\n    wire [7:0] {dest};\n    assign {dest}[0] = v{i}[0];\n"
        for j in range(1, 8):
            pred = f"(neg{i} & (|v{i}[{j-1}:0]))"
            if split and j > split:
                low = f"(|v{i}[{split-1}:0])"
                high = f"(|v{i}[{j-1}:{split}])"
                pred = [
                    f"((neg{i} & {low}) | (neg{i} & {high}))",
                    f"(neg{i} & ({low} | {high}))",
                    f"((neg{i} & {low}) | (|({{{j-split}{{neg{i}}}}} & v{i}[{j-1}:{split}])))",
                ][style]
            elif not style:
                pred = f"(|({{{j}{{neg{i}}}}} & v{i}[{j-1}:0]))"
            body += f"    assign {dest}[{j}] = v{i}[{j}] ^ {pred};\n"
    s = s[:a] + body + s[s.index("    wire [7:0] magnitude", b) :]
    if not msb:
        s = s.replace("{dividend[7] & (~sign | ~|dividend[6:0]), abs_in[6:0]}", "abs_in")
    s = s.replace("conditional_neg(divisor, ~(sign & divisor[7]))", "neg_d")
    return (
        s[: s.index("    assign result")]
        + "    assign result = {rem_out, quo_out};\n"
        + s[s.index("    wire [7:0] g =") :]
    )


def generate():
    for i in range(4):
        for n in range(24):
            p = [3] * 4
            p[i] = n
            k = (p, 0, 1)
            yield k, build(*k)
    r = Random(1008)
    for _ in range(175):
        k = (
            [r.choice([3, 3, 0, 8, r.randrange(24)]) for _ in range(4)],
            r.randrange(16),
            r.choice([1, 1, 0]),
        )
        yield k, build(*k)
