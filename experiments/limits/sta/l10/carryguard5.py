"""Factor the accumulator activity test out of groups of raw carries."""

from random import Random
from run10 import parent

CASE = 5
HYPOTHESIS = "任意进位有效都说明当前在累加。让部分进位用原始输入独立计算，到组尾再合入活动状态。"
GUARD = "加载、保持和累加的使能不同。空闲保留输出和最高两位，复位和第四拍的有效脉冲不能移动。"
WIN = "保留获益组的活动状态提取位置，重查末段扇出。"
MISS = "早算的原始进位与半和失去共享，转向半和与和位的门级复用。"


def build(mask, alternate, pg, gate, raw, keep):
    s = parent(5)
    a = s.index("    wire [7:0] c;")
    b = s.index("    wire [7:0] low")
    k = lambda i: "(* keep *) " if keep >> i & 1 else ""
    lines = [
        f"    {k(0)}wire [7:0] raw_g = data_out[7:0] & data_in;",
        "    wire [7:0] c;",
        "    assign c[0] = 0;",
    ]
    for i in range(1, 9):
        use = (mask >> i) & 1
        start = 0 if use else (2 if i == 5 else 6 if i == 8 else i - 1)
        seed = f"c[{start}]"

        def p(j):
            return f"raw_p[{j}]" if use or raw >> j & 1 else f"p[{j}]"

        def g(j):
            return ("raw_g" if use else "g") + f"[{j}]"

        def add(j, prev):
            return (
                f"({p(j)} & ({g(j)} | {prev}))"
                if alternate >> j & 1
                else f"({g(j)} | ({p(j)} & {prev}))"
            )

        if start == i - 1 and start:
            expr = add(start, seed)
        else:
            expr = g(start)
            for j in range(start + 1, i):
                expr = add(j, expr)
            if start:
                wire = k(1 if i == 5 else 3)
                lines.append(f"    {wire}wire gen{i} = {expr};")
                pr = f"&raw_p[{i-1}:{start}]" if pg >> (i == 8) & 1 else f"&p[{i-1}:{start}]"
                lines.append(f"    {k(2 if i==5 else 4)}wire pass{i} = {pr};")
                expr = f"gen{i} | (pass{i} & {seed})"
        if use:
            expr = f"more & ({expr})" if not gate >> i & 1 else f"({expr}) & more"
        dest = f"assign c[{i}]" if i < 8 else "wire co"
        lines.append(f"    {dest} = {expr};")
    return s[:a] + "\n".join(lines) + "\n" + s[b:]


def generate():
    for m in range(4, 512, 4):
        k = (m, 152, 1, 0, 94, 30)
        yield k, build(*k)
    r = Random(1005)
    for _ in range(128):
        k = (
            r.choice([16, 32, 64, 128, 256, 480, 0, r.randrange(512)]),
            r.choice([152, 0, r.randrange(256)]),
            r.randrange(4),
            r.randrange(512),
            r.choice([94, 255, 0]),
            r.choice([30, 31, 0, r.randrange(32)]),
        )
        yield k, build(*k)
