"""Test complementary storage and separate first-slot reset and hold terms."""

from random import Random
from fold6 import build as fold

CASE = 6


def build(zero, ctrl, mid, flag, flip, hold, enable, reset, storage, gate):
    s = fold(zero, ctrl, mid, flag, 6, flip, hold, enable, 0, 0, reset)
    if storage:
        s = s.replace(
            "reg [3:0] slot0, slot1, slot2, slot3;",
            """reg [3:0] inverted, slot1, slot2, slot3;
    wire [3:0] slot0 = ~inverted;""",
        )
        s = s.replace("slot0 <= ", "inverted <= ~(").replace(
            "slot0;\n        slot1 <=", "slot0);\n        slot1 <="
        )
        s = s.replace("& slot0);\n        slot1 <=", "& slot0));\n        slot1 <=")
    if gate and zero >= 4:
        expr = ["", "EN & ~Rst & EMPTY", "(EN & EMPTY) & ~Rst", "~(~EN | Rst | levels[0])"][gate]
        s = s.replace("{4{EN & ~Rst & EMPTY}}", "{4{fill0}}")
        tag = "    (* keep *) wire lo =" if enable & 1 else "    wire lo ="
        assert tag in s
        s = s.replace(tag, f"    (* keep *) wire fill0 = {expr};\n" + tag)
    return s


def generate():
    r = Random(632)
    for _ in range(580):
        zero = r.choice([0, 1, 3, 4, 4, 5, 5, 6, 6])
        k = (zero,) + tuple(
            r.choice(p)
            for p in (
                [0, 1, 1, 1, 3],
                [0, 1, 1, 1, 2],
                [1, 2, 3, 3],
                [0, 0, 0, 4, 2, 6],
                [0, 0, 0, 1, 1, 15],
                [0, 0, 0, 1, 2, 4, 8, 15, r.randrange(16)],
                [0, 1, 2, 2, 2],
                [0, 1, 1],
                range(4),
            )
        )
        yield k, build(*k)
