"""Factor the late subtract decision outside the selected register writes."""

from random import Random
from run13 import parent

CASE = 8
HYPOTHESIS = (
    "余数第 6 位经写回选择抵达两个终点。尝试先按移位方向选好被减数与差值，再由试减结果决定是否采用。"
)
GUARD = "装载和复位都必须清零高七位，末拍差值最高位为零。复位后未知除数由 CO 隔离。"
WIN = "对同一余数位的两个写回终点分别选顺序，复测两个相邻差位的负载。"
MISS = "先做移位选择会复制差值选择器，使用原来先选差值后移位的结构。"


def build(mask, style, hold, reverse, *, guard_reset=True):
    s = parent(8)
    a = s.index("    always @(posedge clk)")
    b = s.index("        SR[15:9] <=")
    top = ""
    code = ""
    attr = lambda i: "(* keep *) " if hold >> i & 1 else ""
    for j in range(1, 8):
        value = f"(advance & next_r[{j-1}]) | (stay & next_r[{j}])"
        if mask >> (j - 1) & 1:
            v = f"before{j}"
            d = f"after{j}"
            t = f"toggle{j}"
            sub = f"(advance & sub[{j-1}])" + (f" | (stay & sub[{j}])" if j < 7 else "")
            delta = f"(advance & delta[{j-1}]) | (stay & " + (f"delta[{j}])" if j < 7 else "r[7])")
            top += f"    {attr(0)}wire {v} = (advance & r[{j-1}]) | (stay & r[{j}]);\n"
            if style == 3:
                top += f"    {attr(1)}wire {t} = {delta};\n"
            else:
                top += f"    {attr(1)}wire {d} = {sub};\n"
            value = [
                f"CO ? {d} : {v}",
                f"({v} & ~CO) | ({d} & CO)",
                f"({v} | CO) & ({d} | ~CO)",
                f"{v} ^ (CO & {t})",
            ][style]
        if style == 2 and guard_reset and mask >> (j - 1) & 1:
            value = value.replace("CO", "(CO & ~rst)")
        code += f"        SR[{8+j}] <= {value};\n"
    if reverse:
        code = "\n".join(reversed(code.splitlines())) + "\n"
    return s[:a] + top + s[a:b] + code + s[s.index("    end\nendmodule", b) :]


def generate():
    for m in [16, 32, 64, 48, 96, 112, 120, 127]:
        for t in range(4):
            for h in range(4):
                p = [m, t, h, 0]
                yield p, build(*p)
    r = Random(1308)
    for _ in range(115):
        p = [r.randrange(1, 128), r.randrange(4), r.randrange(4), r.randrange(2)]
        yield p, build(*p)
