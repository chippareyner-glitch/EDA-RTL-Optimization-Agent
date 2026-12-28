"""Retain complementary read signals so mapping may use both flop outputs."""

from random import Random
from run11 import parent

CASE = 6
HYPOTHESIS = "generic 的最长路径经过首槽寄存器的显式反相器。保留读端实际用到的正、反信号，测试能否复用触发器反向输出。"
GUARD = "不改变状态转移，端口只在读有效时可见。输出复位、满标志和空读 X 均由原控制生成。"
WIN = "只保留反向读口实际需要的极性，复测另一条最长路径和写门控。"
MISS = "保留反相信号并不能保证复用触发器的反向输出，停止扩展 keep 组合。"


def build(mask, outer, inner, hold, ctrl, read):
    s = parent(6)
    for j in range(4):
        if mask >> j & 1:
            s = s.replace(f"wire [3:0] slot{j}", f"(* keep *) wire [3:0] slot{j}")
    if ctrl & 1:
        s = s.replace("state ^ 3'd0", "state").replace(
            "({3{~Rst}} & {hi,middle,lo}) ^ 3'd0", "{3{~Rst}} & {hi,middle,lo}"
        )
    if ctrl & 2:
        s = s.replace("~(~rd1)", "rd1").replace("~(~rd2)", "rd2")
    if ctrl & 4:
        s = s.replace("~slot1)", "inv1)").replace("~slot2)", "inv2)")
    if outer:
        a = s.index("    wire [3:0] part0")
        b = s.index("    wire [3:0] part1")
        val = [
            "",
            "({4{levels[0]}} | inverted) & ({4{~levels[2]}} | inv3)",
            "~(({4{levels[2]}} & slot3) | ({4{EMPTY}} & slot0))",
            "~(({4{EMPTY}} & ~inverted) | ({4{levels[2]}} & ~inv3))",
        ][outer]
        s = s[:a] + f"    wire [3:0] part0 = {val};\n" + s[b:]
    if inner:
        a = s.index("    wire [3:0] part1")
        b = s.index("    wire [3:0] word")
        val = [
            "",
            "({4{rd1}} | inv1) & ({4{rd2}} | inv2)",
            "~(({4{~rd2}} & slot2) | ({4{~rd1}} & slot1))",
        ][inner]
        s = s[:a] + f"    wire [3:0] part1 = {val};\n" + s[b:]
    if read:
        s = s.replace("~part0 | ~part1", "~(part0 & part1)")
    for j in range(2):
        if hold >> j & 1:
            s = s.replace(f"wire [3:0] part{j}", f"(* keep *) wire [3:0] part{j}")
    return s


def generate():
    for m in range(16):
        for c in [0, 1, 2, 3, 7]:
            p = (m, 0, 0, 0, c, 0)
            yield p, build(*p)
    r = Random(1106)
    for _ in range(243):
        p = tuple(
            r.choice(v)
            for v in (range(16), [0, 0, 1, 2, 3], [0, 0, 0, 1, 2], [0, 0, 1, 2, 3], range(8), range(2))
        )
        yield p, build(*p)
