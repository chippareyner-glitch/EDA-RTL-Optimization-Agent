"""Test sharing the load/clear test between occupancy bits and their write enables."""

from itertools import product
from random import Random
from run13 import parent

CASE = 6
HYPOTHESIS = (
    "首槽写控制、三个深度位和满标志都依赖 EN 且非复位，将这个共同项提前计算。各位单独选择保持方式。"
)
GUARD = "满标志在复位保持，深度和首槽在使能且复位时清零。首槽之外的无效字不读取。"
WIN = "用带保持条件的译码控制不同状态位，分别检查读路径和三个深度位。"
MISS = "显式共用写控制未能缩短两个流程的读写路径，保留原来的深度控制。"


def build(styles, zero, full, attr, pol):
    s = parent(6)
    a = s.index("    wire keep0 =")
    b = s.index("    wire lo =", a)
    k = lambda i: "(* keep *) " if attr >> i & 1 else ""
    s = s[:a] + f"""    {k(0)}wire update = EN & ~Rst;
    {k(1)}wire push = update & ~RW;
    {k(2)}wire keep0 = ~(EN & (Rst | EMPTY));
    {k(3)}wire write0 = update & EMPTY;
""" + s[b:]
    src = ["EN & ~Rst & EMPTY", "write0", "push & EMPTY", "EN & EMPTY & ~Rst"][zero]
    s = s.replace("EN & ~Rst & EMPTY}}", src + "}}")
    majors = [
        "(push & ~levels[2]) | (update & levels[1])",
        "(push & levels[0]) | (update & levels[2])",
        "(push & levels[1]) | (update & full_now)",
    ]
    a = s.index("        if (EN) state")
    b = s.index("        if (EN) read_valid", a)
    code = ""
    for i, name in enumerate(["lo", "middle", "hi"]):
        en = f"(~EN & levels[{i}])"
        keep = f"~(EN | ~levels[{i}])"
        x = f"update & {name}"
        expr = [
            f"({x}) | {en}",
            f"EN ? (~Rst & {name}) : levels[{i}]",
            f"{majors[i]} | {en}",
            f"{keep} | ({x})",
            f"({x} | {en})",
        ][styles[i]]
        if styles[i] == 4:
            expr = f"({name} | ~update) & (update | levels[{i}]) & ~(EN & Rst)"
        if pol >> i & 1:
            expr = "~(" + expr + ")"
        code += f"        state[{i}] <= {expr};\n"
    code += [
        "        if (update) FULL <= next_full;",
        "        FULL <= (update & next_full) | (~update & FULL);",
        "        FULL <= (push & levels[2]) | (update & EMPTY & full_now) | (~update & FULL);",
    ][full] + "\n"
    s = s[:a] + code + s[b:]
    return s.replace("levels = state ^ 3'd0", f"levels = state ^ 3'd{pol}")


def generate():
    for v in product(range(5), repeat=3):
        p = [list(v), 1, 0, 0, 0]
        yield p, build(*p)
    r = Random(1316)
    for _ in range(256):
        p = [
            [r.randrange(5) for i in range(3)],
            r.randrange(4),
            r.randrange(3),
            r.randrange(16),
            r.choice([0, 0, 0, 0, r.randrange(8)]),
        ]
        yield p, build(*p)
