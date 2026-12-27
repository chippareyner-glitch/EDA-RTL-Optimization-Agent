"""Group shifts one and two through the XOR of both low control bits."""

from random import Random
from rails1 import build as rails

CASE = 1


def build(order, rev, edge, hold, high, center, logic, alt, mid):
    s = rails(order, rev, 4, 0, hold, 2, 0, 0)
    a = s.index("    ", s.index(";", s.index("wire nb3")) + 1)
    b = s.index("    assign out[0]")
    code = []

    def add(bit, name, expr):
        attr = "(* keep *) " if high >> bit & 1 else ""
        code.append(f"    {attr}wire {name} = {expr};")

    add(0, "diff", ["ctrl[0] ^ ctrl[1]", "d1 | d2", "~(d0 | d3)"][logic])
    x = "ctrl[0]" if alt else "ctrl[1]"
    for i in [5, 6]:
        lo, hi = (i + 1, i) if alt else (i, i + 1)
        add(i - 4, f"m{i}", f"{x} ? in[{hi}] : in[{lo}]")
    if edge:
        add(3, "ends", f"{x} ? in[7] : in[4]")
        ends = "(~diff & ends)"
    else:
        ends = "(d0 & in[4]) | (d3 & in[7])"
    first = "(diff & m5)"
    code.append("    assign z[4] = " + (" | ".join((first, ends) if mid else (ends, first))) + ";")
    if center:
        add(4, "odd", "ctrl[1] ? in[7] : in[5]")
    z5 = "(~ctrl[0] & odd) | (d1 & in[6])" if center else "(d0 & in[5]) | (diff & m6)"
    if center:
        code = [line for line in code if "wire m6" not in line]
    code.append(f"    assign z[5] = {z5};")
    code.append("    assign z[6] = (d0 & in[6]) | (d1 & in[7]);")
    code.append("    assign z[7] = d0 & in[7];")
    return s[:a] + "\n".join(code) + "\n" + s[b:]


def generate():
    rng = Random(192)
    for _ in range(322):
        k = tuple(
            rng.choice(opts)
            for opts in (
                [(1, 2, 0, 3), (2, 1, 3, 0), (1, 2, 3, 0), (2, 1, 0, 3)],
                range(2),
                range(2),
                [0, 4, 4, 4, 5, 6, 7],
                range(32),
                range(2),
                [0, 0, 1, 2],
                range(2),
                range(2),
            )
        )
        yield k, build(*k)
