"""Factor the rounding mode into an XOR and a masked residue."""

from random import Random
from refine2 import build as refine
from tie2 import GUARD

CASE = 2
HYPOTHESIS = "将进位条件化为 (r 或 m1·s) 与 (m0 异或 (~m1 或 sign))，把余数和方向并行计算。"
WIN = "模式控制与最低位共同定义首进位，记录哪一段传播项能提前使用余数。"
MISS = "方向和余数拆开未缩短总路径，不再调整同一表达式。"


def build(a, b, cut, mode, ctrl, keep, seed, lo, style):
    s = refine(a, b, cut, 0, mode, 1, 2, 1, 0, style)
    k = lambda i: "(* keep *) " if keep >> i & 1 else ""
    d = ["m0 ^ (~m1 | sign_i)", "m0 ~^ (m1 & ~sign_i)", "(~m1 | sign_i) ^ m0", "(m1 & ~sign_i) ^ ~m0"][
        ctrl & 3
    ]
    z = ["r | (m1 & s)", "(s | r) & (m1 | r)", "(m1 & s) | r"][ctrl >> 2]
    u = s.index("    wire advance")
    v = s.index("    wire up", u)
    s = s[:u] + f"""    {k(0)}wire direction = {d};
    {k(1)}wire residue = {z};
    {k(2)}wire advance = direction & residue;
""" + s[v:]
    x = ["x[0] & advance", "(x[0] & residue) & direction", "(x[0] & direction) & residue"][lo]
    s = s.replace("(* keep *) wire first = x[0] & advance;", f"{k(3)}wire first = {x};")
    for i, pos in enumerate((a, b)):
        if seed >> i & 1:
            s = s.replace(f"first & prop{pos}", f"(x[0] & prop{pos} & residue) & direction")
        elif seed >> (i + 2) & 1:
            s = s.replace(f"first & prop{pos}", f"(x[0] & prop{pos}) & advance")
    return s


def generate():
    for ctrl in range(12):
        for keep in range(16):
            k = (8, 15, 6, 0, ctrl, keep, 0, 0, 57344)
            yield k, build(*k)
    r = Random(10002)
    for _ in range(283):
        k = tuple(
            r.choice(q)
            for q in (
                [7, 8, 8, 8, 9, 10],
                [14, 15, 15, 15, 16, 17],
                [4, 5, 6, 6, 6],
                range(6),
                range(12),
                range(16),
                range(16),
                range(3),
                [0, 57344, 57344, 49152, 122880],
            )
        )
        yield k, build(*k)
