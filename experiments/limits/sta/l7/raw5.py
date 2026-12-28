"""Choose where the active state qualifies the raw generate, propagate and sum."""

from random import Random
from run7 import parent

CASE = 5


def build(a, b, t, mask, style, gate, cut, order, keep):
    v = parent(5)
    start = v.index("    (* keep *) wire [7:0] g")
    end = v.index("    wire [9:0] total")

    def k(i):
        return "(* keep *) " if keep >> i & 1 else ""

    code = f"""    // Only the active accumulation state can produce a carry.
    {k(0)}wire [7:0] g = data_in & data_out[7:0];
    {k(1)}wire [7:0] p = data_in | data_out[7:0];
    wire [7:0] live = a | b;
    wire [7:0] c;
    assign c[0] = 0;
"""

    def stage(i, chain):
        if mask >> i & 1:
            return f"(p[{i}] & (g[{i}] | {chain}))"
        return f"(g[{i}] | (p[{i}] & {chain}))"

    for i in range(1, 9):
        j = a if i == b else t if i == 8 else i - 1
        if j == i - 1:
            expr = stage(j, f"c[{j}]")
        else:
            bit = 4 if i == 8 else 2
            gen = f"g[{j}]"
            for u in range(j + 1, i):
                gen = stage(u, gen)
            code += f"    {k(bit)}wire gen{i} = {gen};\n"
            code += f"    {k(bit+1)}wire pass{i} = &p[{i-1}:{j}];\n"
            expr = f"gen{i} | (pass{i} & c[{j}])"
        if i == 8:
            code += f"    wire co = more & ({expr});\n"
        else:
            code += f"    assign c[{i}] = {expr};\n"
    code += "    wire [7:0] low;\n"
    for i in range(8):
        gi, ci = f"g[{i}]", f"c[{i}]"
        e = [
            f"live[{i}] ^ (more & ({gi} ^ {ci}))",
            f"(live[{i}] ^ (more & {gi})) ^ (more & {ci})",
            f"(live[{i}] & ~(more & {gi})) ^ (more & {ci})",
            f"(a[{i}] ^ b[{i}]) ^ (more & {ci})",
            f"(live[{i}] ^ (more & {ci})) ^ (more & {gi})",
        ][style if i < cut else gate]
        code += f"    assign low[{i}] = {e};\n"
    v = v[:start] + code + v[end:]
    if order & 1:
        v = v.replace("data_in & data_out[7:0]", "data_out[7:0] & data_in")
    if order & 2:
        v = v.replace("co & data_out[8]", "co & prev[8]")
    return v


def generate():
    r = Random(765)
    for _ in range(510):
        k = tuple(
            r.choice(q)
            for q in (
                [1, 2, 2, 3],
                [4, 5, 5, 6],
                [4, 5, 6, 6, 7],
                [0, 152, 88, 92, 254, r.randrange(256)],
                range(5),
                range(5),
                range(1, 8),
                range(4),
                [0, 60, 61, 63, 63, 63, r.randrange(64)],
            )
        )
        if k[0] + 1 < k[1]:
            yield k, build(*k)
