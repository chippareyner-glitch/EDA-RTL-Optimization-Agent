"""Factor the parity bit through the neighboring majority bit."""

from random import Random
from run10 import parent

CASE = 5
HYPOTHESIS = "用当前位非零、进位输出和三输入全一识别奇数个一，替代双异或，让加法器复用已算出的进位。"
GUARD = "输入是门控后的两个加数，不能用未屏蔽的传播项判定为零。无效拍、首拍和末拍沿用原控制。"
WIN = "只在不是进位瓶颈的位上复用多数函数，检查下一进位的负载。"
MISS = "多数函数的扇出增加会让和位等待下一进位，维持半和独立。"


def build(m, n, keep, tap, ps):
    s = parent(5)
    a = s.index("    wire [7:0] low")
    b = s.index("    wire [9:0] total", a)
    out = "    wire [7:0] low;\n"
    for i in range(8):
        c = f"c[{i}]"
        nxt = f"c[{i+1}]" if i < 7 else "co"
        p, g = f"p[{i}]", f"g[{i}]"
        expr = f"half_sum[{i}] ^ {c}"
        if m >> i & 1:
            expr = [
                f"(({p} | {c}) & ~{nxt}) | ({g} & {c})",
                f"({p} | {c}) & (~{nxt} | ({g} & {c}))",
                f"({p} & ~{nxt}) | ({c} & (~{p} | {g}))",
                f"{c} ? (~{p} | {g}) : ({p} & ~{g})",
                f"{{{p} | {c}}} ^ ({nxt} & ~({c} & {g}))",
            ][n]
        out += f"    assign low[{i}] = {expr};\n"
    s = s[:a] + out + s[b:]
    start = s.index("    (* keep *) wire [5:0] tap_g")
    end = s.index("    wire [7:0] np")
    lines = ""
    for i in range(8):
        if keep >> i & 1:
            line = "g" if tap >> i & 1 else "ng"
            lines += f"    (* keep *) wire tap{i} = {line}[{i}];\n"
    if keep != 255 or tap != 222:
        s = s[:start] + lines + s[end:]
    if ps:
        s = s.replace("half_sum = p ^ g", "half_sum = p & ng")
    return s


def generate():
    r = Random(105)
    for i in range(8):
        for j in range(i, 8):
            for n in range(4):
                k = (((1 << (j + 1)) - 1) ^ ((1 << i) - 1), n, 255, 222, 0)
                yield k, build(*k)
    for _ in range(168):
        k = (
            r.randrange(256),
            r.randrange(5),
            r.choice([0, 255, 255, 255, r.randrange(256)]),
            r.choice([222, 222, r.randrange(256)]),
            r.randrange(2),
        )
        yield k, build(*k)
