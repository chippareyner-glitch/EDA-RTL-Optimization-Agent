"""Decouple write and retain enables of dead stack slots."""

from run14 import parent
from itertools import product
from random import Random

CASE = 6
OBSERVED = "空槽允许丢弃，但持平样本没有启用额外写门控。EN 无效仍须保持刚弹出的数据。"
HYPOTHESIS = (
    "EN 有效时，深度之外的空槽可以在非写拍丢弃。让写入与保持均无效，尝试将三个字的反馈化为复合门。"
)
GUARD = "EN 无效时连刚弹出的字都必须继续保留。弹出当拍读取原深度以内的字。复位保留 FULL，不能用它单独判断首槽。"
WIN = "先逐槽证明数据最后一次被读的时刻，再分开写与保持条件。"
MISS = "堆栈深度控制已在关键路径，增加门控会抵消空槽反馈节省。"


def build(rules, modes, keep, read):
    s = parent(6)
    for j, (rule, mode) in enumerate(zip(rules, modes), 1):
        if not rule:
            continue
        tag = f"        inv{j} <="
        a = s.index(tag)
        b = s.index(";", a)
        k = "(* keep *) " if keep >> (j - 1) & 1 else ""
        lower = f"levels[{j-1}]"
        enable = [
            "",
            f"w{j} & ~RW",
            f"w{j} & ~Rst",
            f"w{j} & {lower}",
            f"w{j} & {lower} & ~RW",
            f"w{j}",
            f"w{j} & ~RW",
        ][rule]
        hold = [f"~w{j}"] * 5 + [f"~w{j} & {lower}", f"~w{j} & {lower}"]
        if rule >= 5 and j == 3:
            hold[rule] = f"~w{j} & {lower}"
        p, q = "{4{write" + str(j) + "}}", "{4{save" + str(j) + "}}"
        val = [
            f"~(({p} & dataIn) | ({q} & slot{j}))",
            f"~(({q} & slot{j}) | ({p} & dataIn))",
            f"(~{p} | ~dataIn) & (~{q} | inv{j})",
        ][mode]
        s = s[:a] + f"{tag} {val}" + s[b:]
        s = s.replace(
            "    always @",
            f"    {k}wire write{j} = {enable};\n    {k}wire save{j} = {hold[rule]};\n    always @",
        )
    if read:
        s = s.replace("wire [3:0] slot0", "(* keep *) wire [3:0] slot0")
    return s


def generate():
    for rule, mask, mode, keep in product(range(1, 7), range(1, 8), range(3), [0, 7]):
        p = [[rule if mask >> i & 1 else 0 for i in range(3)], [mode] * 3, keep, 0]
        yield p, build(*p)
    r = Random(146)
    for _ in range(136):
        p = [
            [r.randint(0, 6) for _ in range(3)],
            [r.randrange(3) for _ in range(3)],
            r.randrange(8),
            r.randrange(2),
        ]
        yield p, build(*p)
