"""Compute a two-bit strict comparison before the preceding quotient arrives."""

from itertools import product
from run13 import parent

CASE = 4
HYPOTHESIS = "组合除法的下一步低两位只依赖被除数相邻两位、除数低两位和上一商位。预计算低位比较与进位，再按商位修正。"
GUARD = "严格比较的第 2 位只在 B 低两位是 01 时受上一商位影响。减法进位受影响的条件还包括当前输入位与 B[1] 相等。"
WIN = "把前一级商位的影响拆成可提前计算的修正项，仅在实际减少重复判断的级使用。"
MISS = "预计算低两位的代价重复出现，不能抵消真实关键路径上的延时。"


def build(stages, parts, cmp, select):
    s = parent(4)
    for i in range(8):
        if not stages >> i & 1:
            continue
        start = s.index(f"    begin : stage{i}\n")
        end = s.index("        wire [8:5] high;", start)
        part = s[start:end]
        x = f"A[{i+1}]"
        y = f"A[{i}]"
        lower = [f"{x} & bn[1] | (({x} | bn[1]) & ({y} & bn[0]))", f"A[{i+1}:{i}] > B[1:0]"][cmp]
        carry = [f"{x} & bn[1] | (({x} | bn[1]) & ({y} | bn[0]))", f"A[{i+1}:{i}] >= B[1:0]"][cmp]
        body = ""
        for flag, name, expr, condition in [
            (1, "d", lower, "B[0] & bn[1]"),
            (2, "c", carry, f"B[0] & ({y} ~^ B[1])"),
        ]:
            if not parts & flag:
                continue
            e = [
                f"{name}2 ^ (q[{i+1}] & ({condition}))",
                f"q[{i+1}] ? ({name}2 ^ ({condition})) : {name}2",
            ][select]
            body += f"        wire {name}2 = {expr};\n"
            a = part.index(f"assign {name}[i+1] = ") + len(f"assign {name}[i+1] = ")
            b = part.index(";", a)
            part = part[:a] + f"(i==1) ? ({e}) : (" + part[a:b] + ")" + part[b:]
        part = part.replace("        genvar i;", body + "        genvar i;")
        s = s[:start] + part + s[end:]
    return s


def generate():
    for q in product((255, 85, 170, 1, 128), [1, 2, 3], range(2), range(2)):
        yield q, build(*q)
