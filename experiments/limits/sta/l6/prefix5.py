"""Bypass a chosen span of the middle carry chain using the raw input propagates."""

from random import Random
from run6 import parent

CASE = 5


def build(start, stop, top, carry, frm, group, mask, inv, high):
    v = parent(5)
    a = v.index("    assign c[1]")
    b = v.index("    wire [9:0] total")

    def k(i):
        return "(* keep *) " if mask >> i & 1 else ""

    def prop(i):
        return ("raw_p" if carry >> i & 1 else "p") + f"[{i}]"

    def stage(i, e):
        return f"({prop(i)} & (g[{i}] | ({e})))" if frm >> i & 1 else f"(g[{i}] | ({prop(i)} & ({e})))"

    body = ""
    for i in range(1, 9):
        j = start if i == stop else top if i == 8 else i - 1
        if j == i - 1:
            expr = stage(j, f"c[{j}]")
        else:
            gen = f"g[{j}]"
            for l in range(j + 1, i):
                gen = stage(l, gen)
            part = ["p", "raw_p", "half_sum"][group >> int(i == 8) * 2 & 3]
            bit = 2 if i == 8 else 0
            body += f"    {k(bit)}wire gen{i} = {gen};\n"
            body += f"    {k(bit+1)}wire pass{i} = &{part}[{i-1}:{j}];\n"
            expr = f"gen{i} | (pass{i} & c[{j}])"
        body += f"    assign c[{i}] = {expr};\n" if i < 8 else f"    wire co = {expr};\n"
    v = v[:a] + body + "    wire [7:0] low = half_sum ^ c;\n" + v[b:]
    if inv & 1:
        v = v.replace("p ^ g;", "p & ~g;")
    if inv & 2:
        v = v.replace("(* keep *) wire [7:0] g", "wire [7:0] g")
    if high & 1:
        v = v.replace("co & data_out[8]", "co & prev[8]")
    if high & 2:
        v = v.replace("more | (tail & ~valid_in)", "more | ~go")
    return v


def generate():
    r = Random(625)
    for _ in range(526):
        a = r.randrange(1, 5)
        k = (
            a,
            r.randrange(a + 2, 8),
            r.choice([4, 5, 6, 6, 7]),
            r.choice([2, 4, 6, 6, 6, 10, 14, 30, 62, 126]),
            r.choice([0, 0, 0, 0, 42, 84, 126]),
            r.randrange(3) + 4 * r.randrange(3),
            r.randrange(16),
            r.choice([0, 0, 0, 1, 2, 3]),
            r.choice([0, 0, 0, 1, 2, 3]),
        )
        yield k, build(*k)
    from nearby import neighbors

    center = (2, 5, 6, 62, 0, 1, 15, 0, 0)
    for k in neighbors(
        center,
        (
            [1, 3, 4],
            [4, 6, 7],
            range(3, 8),
            range(0, 128, 2),
            range(0, 128, 2),
            [0, 1, 2, 4, 5, 6, 8, 9, 10],
            range(16),
            range(4),
            range(4),
        ),
        270,
        56,
    ):
        if k[0] + 1 < k[1]:
            yield k, build(*k)
