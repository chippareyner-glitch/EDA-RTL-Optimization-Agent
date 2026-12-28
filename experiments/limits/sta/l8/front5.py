"""Explore which adjacent generate terms should share a carry boundary."""

from random import Random
from polarity5 import build as bits

CASE = 5


def build(positive, raw, ctrl, first, second, mode, keep, half, reverse):
    s = bits(255 ^ positive, positive, half, 2, 0, raw, ctrl, 0)
    a = s.index("    assign c[1]")
    b = s.index("    wire [7:0] low")

    def prop(i):
        return ("raw_p" if (raw >> i) & 1 else "p") + f"[{i}]"

    def stage(i, last):
        return (
            f"({prop(i)} & (g[{i}] | {last}))" if mode >> i & 1 else f"(g[{i}] | ({prop(i)} & {last}))"
        )

    code = "    assign c[1] = g[0];\n"
    for i in range(2, 9):
        j = first if i == 5 else second if i == 8 else i - 1
        if i - 1 == j:
            expr = stage(j, f"c[{j}]")
        else:
            bit = 2 * int(i == 8)
            gen = f"g[{j}]"
            for h in range(j + 1, i):
                gen = stage(h, gen)
            attr = lambda k: "(* keep *) " if keep >> k & 1 else ""
            p = "raw_p" if i == 5 else "p"
            code += f"    {attr(bit)}wire gen{i} = {gen};\n    {attr(bit+1)}wire pass{i} = &{p}[{i-1}:{j}];\n"
            expr = f"gen{i} | (pass{i} & c[{j}])"
            if reverse >> bit & 1:
                expr = f"(c[{j}] & pass{i}) | gen{i}"
        code += f"    assign c[{i}] = {expr};\n" if i < 8 else f"    wire co = {expr};\n"
    return s[:a] + code + s[b:]


def generate():
    r = Random(822)
    for m in range(0, 256, 2):
        k = (4, 94, 3, 2, 6, m, 15, 2, 0)
        yield k, build(*k)
    for _ in range(527):
        k = tuple(
            r.choice(q)
            for q in (
                [4, 4, 4, 0, 12, 36, 68, 132, 252, r.randrange(256)],
                [94, 94, 94, 30, 90, 126, 222],
                [0, 1, 2, 3, 3, 3],
                [1, 2, 2, 2, 3],
                [4, 5, 6, 6, 6, 6],
                [152, 152, 156, 88, 24, 220, 252, r.randrange(256)],
                [15, 15, 15, 15, 13, 14, 11, 7],
                [0, 1, 2, 2, 2, 3],
                [0, 0, 0, 1, 4, 5],
            )
        )
        yield k, build(*k)
