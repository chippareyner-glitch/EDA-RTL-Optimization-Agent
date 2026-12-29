"""Allow each low output to borrow a two-input column from either neighbor."""

from itertools import product
from random import Random
from run13 import parent

CASE = 1
HYPOTHESIS = "四个低位输出可与相邻行共用两输入列，单独选择哪些行组合整列，哪些行保持逐项译码。"
GUARD = "列选择只能跨同一控制位的相邻输出共享。高位补零，所有 2,048 组输入逐一穷举。"
WIN = "共享仅出现在实际被两行使用的列，保留与译码混用的边界。"
MISS = "多路选择器和末级门控增加时延，未从相邻行共享中获益。"


def build(mask, style, inv, protect, cross):
    s = parent(1)
    a = s.index("    wire l0")
    b = s.index("    wire pair")
    src = ""
    step = 1 if cross else 2
    high = f"ctrl[{int(not cross)}]"
    low = f"ctrl[{cross}]"
    for i in range(4 + 3 - step):
        f, g = f"in[{i}]", f"in[{i+step}]"
        val = [
            f"({high} & {g}) | (~{high} & {f})",
            f"{high} ? {g} : {f}",
            f"(~{high} | {g}) & ({high} | {f})",
        ][style]
        k = "(* keep *) " if protect & 1 else ""
        src += f"    {k}wire pair{i} = {val};\n"
    for i in range(4):
        if (mask >> i) & 1:
            x, y = f"pair{i}", f"pair{i+3-step}"
            h = [
                f"~(s | ({x} & ~{low}) | ({y} & {low}))",
                f"~(s | ({low} ? {y} : {x}))",
                f"~s & ({low} | ~{x}) & (~{low} | ~{y})",
                f"~(s | ({y} & {low}) | ({x} & ~{low}))",
            ][inv]
            keep = "(* keep *) " if protect & 2 else ""
            src += f"    {keep}wire h{i} = {h};\n"
            s = s.replace(f"(l{i} & h{i})", f"h{i}")
        else:
            start = s.index(f"    wire l{i}")
            src += s[start : s.index("\n", s.index(";", s.index(f"wire h{i}"))) + 1]
    return s[:a] + src + s[b:]


def generate():
    for m in [3, 6, 12, 7, 14, 15, 10, 5]:
        for t, u, v in product([0, 1], range(4), [0, 2]):
            p = [m, t, u, v, int(m in [10, 5])]
            yield p, build(*p)
    r = Random(1301)
    for _ in range(141):
        p = [r.randint(1, 15), r.randrange(3), r.randrange(4), r.randrange(4), r.randrange(2)]
        yield p, build(*p)
