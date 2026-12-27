"""Explore decompositions with a shared two-bit decoder before or after data selection."""

import random
from itertools import permutations
from shift_decode import generate_one


def build(order, first, terms, inv, cut, formula, mux, gate):
    a, b, c = order
    d = 1 << c
    s = generate_one(order, 0, 0, 0, 0, 0).split("    assign z[7]")[0]

    def sh(row, i):
        lo = f"{row}[{i}]"
        if i + d >= 8:
            return f"(~s & {lo})"
        hi = f"{row}[{i + d}]"
        return [f"s ? {hi} : {lo}", f"(~s & {lo}) | (s & {hi})", f"(s | {lo}) & (~s | {hi})"][formula]

    if first:
        for i in range(8):
            s += f"    assign z[{i}] = {sh('in', i)};\n"
    src = "z" if first else "in"
    dest = "out" if first else "z"
    for i in range(8):

        def val(j):
            h = i + ((j & 1) << a) + ((j >> 1) << b)
            return f"{src}[{h}]" if h < 8 else "1'b0"

        pol = (inv >> (0 if i < cut else 1)) & 1
        cells = []
        for j in terms:
            if val(j) == "1'b0" and not pol:
                continue
            ctrl = f"dec[{j}]"
            if gate and not first and i < d and not pol:
                ctrl = f"({ctrl} & ~s)"
            cells.append(f"(~{ctrl} | {val(j)})" if pol else f"({ctrl} & {val(j)})")
        op = " & " if pol else " | "
        v = op.join(cells)
        if mux >> i & 1 and not (gate and not first and i < d):
            v = f"ctrl[{b}] ? (ctrl[{a}] ? {val(3)} : {val(2)}) : (ctrl[{a}] ? {val(1)} : {val(0)})"
        s += f"    assign {dest}[{i}] = {v};\n"
    if not first:
        for i in range(8):
            expr = sh("z", i)
            if gate and i < d and not ((inv >> (0 if i < cut else 1)) & 1):
                expr = f"z[{i}] | (s & z[{i + d}])"
            s += f"    assign out[{i}] = {expr};\n"
    return s + "endmodule\n"


def generate(i):
    assert i == 1
    rand = random.Random(327)
    for n in range(750):
        p = rand.choice(list(permutations(range(3))))
        o = rand.choice(list(permutations(range(4))))
        mask = rand.choice([0, 0, 0, 0xF0, 0xC0, 0x30, rand.randrange(256)])
        yield (
            f"split-{n}",
            build(
                p,
                rand.randrange(2),
                o,
                rand.randrange(4),
                rand.randrange(2, 8),
                rand.randrange(3),
                mask,
                rand.randrange(2),
            ),
        )
