"""Use the existing speculative stack write strobes to qualify occupancy changes."""

from itertools import product
from random import Random
from run13 import parent

CASE = 6
HYPOTHESIS = "深度只在 EN 有效时更新。复用预写使能、相邻占用位和空标志，减少深度首尾的冗余译码。"
GUARD = "未复位前指针未知，入栈和出栈均须保持原 X 语义。复位只清深度和首槽，FULL 独立保持。"
WIN = "以使能为前提使用相邻占用位的蕴含关系，保留未知状态的独立验证。"
MISS = "最佳实现只与先前的深度更新打平，保持原来的更新。"


def build(lo, flag, hi, mid, reset, attr):
    s = parent(6)
    a = s.index("    wire lo =")
    b = s.index("    always @", a)
    code = ""
    for j, (name, expr) in enumerate(
        [
            (
                "lo",
                [
                    "levels[1] | (~RW & ~levels[2])",
                    "levels[1] | (~RW & w2)",
                    "levels[1] | (~RW & w1)",
                    "levels[1] | (~RW & ~full_now)",
                    "levels[1] | (~RW & ~levels[1])",
                ][lo],
            ),
            (
                "middle",
                [
                    "levels[0] & (~RW | levels[2])",
                    "RW ? levels[2] : levels[0]",
                    "levels[0] & ~(RW & w2)",
                ][mid],
            ),
            (
                "hi",
                ["levels[1] & (~RW | FULL)", "RW ? full_now : levels[1]", "levels[1] & ~(RW & w3)"][
                    hi
                ],
            ),
            (
                "next_full",
                [
                    "(~RW & levels[2]) | (EMPTY & full_now)",
                    "levels[2] & (~RW | w1)",
                    "levels[2] & (~RW | EMPTY)",
                    "levels[2] & (~RW | ~levels[1])",
                    "levels[2] & (~RW | w2)",
                    "levels[2] & ~(RW & levels[0])",
                ][flag],
            ),
        ]
    ):
        k = "(* keep *) " if attr >> j & 1 else ""
        code += f"    {k}wire {name} = {expr};\n"
    s = s[:a] + code + s[b:]
    if reset:
        s = s.replace(
            "if (EN) state <= ({3{~Rst}} & {hi,middle,lo}) ^ 3'd0;",
            "state <= ({3{EN & ~Rst}} & {hi,middle,lo}) | ({3{~EN}} & state);",
        )
    return s


def generate():
    for lo, flag, hi, mid in product(range(4), range(4), range(3), range(3)):
        p = [lo, flag, hi, mid, 0, 0]
        yield p, build(*p)
    r = Random(136)
    for _ in range(139):
        p = [
            r.randrange(4),
            r.choice([0, 1, 2, 3, 5]),
            r.randrange(3),
            r.randrange(3),
            r.randrange(2),
            r.randrange(16),
        ]
        yield p, build(*p)
