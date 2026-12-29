"""Use a one-cold product at the read port, including the value on reset."""

from run14 import parent
from itertools import product
from random import Random

CASE = 6
OBSERVED = "读口改用未选槽为一的与归约，面积多 1.197 µm²，延时多 4 ps。"
HYPOTHESIS = "输出可读时四个槽恰有一项被选。先对两个外槽做或与非，再用反相内槽合成末级，测试可否缩短首槽反相路径。"
GUARD = "读有效时占用码连续，弹出前非空，故新深度必在 0 到 3。复位选择已清零的首槽，未读时输出仍为 X。"
WIN = "利用读有效时恰有一个选通，交换输出为与归约和非选位为一的形式。"
MISS = "反向译码与额外的反相器未在两条流程一起变快，保留原来的读口。"


def build(perm, style, keep, pos, write):
    s = parent(6)
    a = s.index("    (* keep *) wire rd1")
    b = s.index("    assign dataOut")
    k = lambda i: "(* keep *) " if keep >> i & 1 else ""
    lines = """    // The selected slot is unique whenever dataOut is defined.
"""
    terms = {}
    for j in range(4):
        e = ["EMPTY", "(levels[0] & ~levels[1])", "(levels[1] & ~levels[2])", "levels[2]"][j]
        n = "~" if pos >> j & 1 else ""
        lines += f"    {k(int(j in (1,2)))}wire sel{j} = {n}{e};\n"
        terms[j] = [f"({{4{{~({n}sel{j})}}}} | slot{j})", f"~({{4{{{n}sel{j}}}}} & ~slot{j})"]
    x, y, z, t = perm
    lines += f"    {k(2)}wire [3:0] outer_miss = ~({terms[x][style&1]} & {terms[y][style&1]});\n"
    lines += f"    {k(3)}wire [3:0] inner_miss = ~({terms[z][style>>1]} & {terms[t][style>>1]});\n"
    lines += "    wire [3:0] word = ~(outer_miss | inner_miss);\n"
    s = s[:a] + lines + s[b:]
    if write & 1:
        s = s.replace("({4{w2}} & ~dataIn) | ({4{~w2}} & inv2)", "w2 ? ~dataIn : inv2")
    if write & 2:
        s = s.replace(
            "inv1 <= w1 ? ~dataIn : inv1", "inv1 <= ~(({4{w1}} & dataIn) | ({4{~w1}} & slot1))"
        )
    if write & 4:
        s = s.replace(
            "inv3 <= w3 ? ~dataIn : inv3", "inv3 <= ~(({4{w3}} & dataIn) | ({4{~w3}} & slot3))"
        )
    return s


def generate():
    groups = [[0, 3, 1, 2], [0, 3, 2, 1], [3, 0, 1, 2], [1, 2, 0, 3]]
    for p in product(groups, range(4), [0, 2, 6, 7], [0, 6, 9, 15], [0]):
        yield p, build(*p)
    r = Random(1462)
    for _ in range(109):
        p = [r.sample(range(4), 4), r.randrange(4), r.randrange(16), r.randrange(16), r.randrange(8)]
        yield p, build(*p)
