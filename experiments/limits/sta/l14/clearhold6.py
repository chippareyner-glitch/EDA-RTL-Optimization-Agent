"""Release a dead slot's feedback during synchronous stack reset."""

from run14 import parent
from itertools import product
from random import Random

CASE = 6
OBSERVED = "单独放开第 1 槽的反馈，在 synth 省 0.798 µm²，generic 多 1.330 µm²。总分下降，保留原写法。"
HYPOTHESIS = "允许复位时丢弃高槽反馈而不限制写通路，分别译码存储与覆盖条件，尝试将两级保持门缩为一级。"
GUARD = "复位只在 EN 有效时清空栈。首槽存放复位读值，不能丢弃。高槽再次读出前必先被写入。"
WIN = "区分读口可见数据和已经失效的高槽，联合优化占用标志与反馈门。"
MISS = "反馈需要额外的选择信号，收益不足以支付控制开销。"


def build(mask, forms, pin, pol):
    s = parent(6)
    if pol:
        s = s.replace("3'd0", f"3'd{pol}")
    for i in (1, 2, 3):
        if not (mask >> (i - 1) & 1):
            continue
        flag = f"levels[{i}]" if i < 3 else "FULL"
        k = lambda j: "(* keep *) " if pin >> j & 1 else ""
        h = [
            f"~EN | (~Rst & {flag})",
            f"~(EN & (Rst | ~{flag}))",
            f"~EN | ({flag} & ~Rst)",
            f"~w{i} & ~(EN & Rst)",
        ][forms % 4]
        s = s.replace(
            f"    wire w{i} = EN & ~{flag};",
            f"    {k(0)}wire w{i} = EN & ~{flag};\n    {k(1)}wire save{i} = {h};",
        )
        a = s.index(f"        inv{i} <=")
        b = s.index(";", a)
        p, q = f"{{4{{w{i}}}}}", f"{{4{{save{i}}}}}"
        expr = [
            f"~(({p} & dataIn) | ({q} & slot{i}))",
            f"~(({q} & slot{i}) | ({p} & dataIn))",
            f"(~{q} | inv{i}) & (~{p} | ~dataIn)",
        ][forms // 4]
        s = s[:a] + f"        inv{i} <= {expr}" + s[b:]
    return s


def generate():
    for p in product([7, 3, 6, 4, 1, 2, 5], [0, 1, 4, 8, 3], [0, 1, 2, 3], [0]):
        yield p, build(*p)
    r = Random(14699)
    for _ in range(130):
        p = (r.choice([3, 6, 7, 7]), r.randrange(12), r.randrange(4), r.randrange(8))
        yield p, build(*p)
