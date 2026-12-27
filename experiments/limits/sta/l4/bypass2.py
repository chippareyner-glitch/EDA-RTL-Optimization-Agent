"""Precompute a wide propagation term separately from the rounding mode."""

from random import Random
from taps2 import build as taps

CASE = 2


def build(a, b, ctrl, split, lsb, mask, join, flip):
    s = taps([a, b], ctrl, 0, 0, 6, 7, 0)
    if ctrl == 2:
        s = s.replace(
            "m0 ? (m1 & ~sign_i & (r | s)) : (m1 ? ((r | s) & sign_i) : r)",
            "((~m0 & r) | m1) & (~m1 | ((m0 ^ sign_i) & (r | s)))",
        )
    if lsb:
        e = [
            "",
            "(x[0] | up) & ~first",
            "(x[0] | (advance & (s | m1 | m2))) & ~first",
            "x[0] ? ~advance : (advance & (s | m1 | m2))",
        ][lsb]
        s = s.replace("        assign y[0] = x[0] ^ up;\n", "").replace(
            "        wire c1 = first;", f"        assign y[0] = {e};\n        wire c1 = first;"
        )
    for j, pos in enumerate([a, b]):
        root = (1, 0, a, 1)[join] if j == 1 else (0 if join == 1 else 1)
        seed = {1: "first", 0: "advance", a: f"c{a}"}[root]
        k = lambda m: "(* keep *) " if mask & m else ""
        eq = f"&x[{pos-1}:{root}]"
        if flip:
            eq = "~(" + eq + ")"
        rhs = f"({eq})"
        lead = ""
        if (split >> j) & 1:
            lead = f"(* keep *) wire prop{pos} = {eq};\n        "
            rhs = f"prop{pos}"
        if flip:
            rhs = "~" + rhs
        expr = f"{seed} & {rhs}"
        if join == 3 and j == 1:
            expr = f"{seed} & {rhs} & (&x[{a-1}:1])"
        prev = f"(* keep *) wire c{pos} = first & (&x[{pos-1}:1]);"
        s = s.replace(prev, lead + f"{k(1<<j)}wire c{pos} = {expr};")
    return s


def generate():
    r = Random(1138)
    for _ in range(670):
        k = tuple(
            r.choice(p)
            for p in (
                [3, 4, 5, 6, 7, 7, 7, 8, 9],
                [12, 13, 14, 15, 15, 16, 17, 17, 17, 18],
                [0, 0, 1, 2, 3, 3],
                [0, 1, 2, 2, 3],
                [0, 0, 1, 2, 3],
                [1, 2, 3, 3],
                [0, 0, 1, 2, 2, 3],
                [0, 0, 1],
            )
        )
        yield k, build(*k)
