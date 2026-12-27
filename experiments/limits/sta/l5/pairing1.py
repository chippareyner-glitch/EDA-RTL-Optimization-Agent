"""Share muxes at adjacent high outputs using either low shift bit as selector."""

from random import Random
from rails1 import build as rails

CASE = 1


def build(rev, order, hold, edge, middle, mux, mask, inv):
    s = rails(order, rev, 4, 0, hold, 2, 0, inv)
    a = s.index("    ", s.index(";", s.index("wire nb3")) + 1)
    b = s.index("    assign out[0]")
    code = []
    for i, (l, h) in enumerate(((4, 6), (5, 7), (4, 5), (6, 7), (5, 6))):
        sel = f"ctrl[{int(h-l==2)}]"
        x, y = f"in[{l}]", f"in[{h}]"
        expr = [
            f"{sel} ? {y} : {x}",
            f"({sel} & {y}) | (~{sel} & {x})",
            f"({sel} | {x}) & (~{sel} | {y})",
        ][mux]
        attr = "(* keep *) " if mask >> i & 1 else ""
        code.append(f"    {attr}wire p{l}{h} = {expr};")
    c = ["ctrl[0]", "ctrl[1]"][middle & 1]
    x, y = [("p46", "p57"), ("p45", "p67")][middle & 1]
    alt = ["(d1 | d3)", "(d2 | d3)"][middle & 1]
    alt_n = ["(d0 | d2)", "(d0 | d1)"][middle & 1]
    z4 = [
        f"({c} & {y}) | (~{c} & {x})",
        f"({c} & {y}) | ({alt_n} & {x})",
        f"({alt} & {y}) | (~{c} & {x})",
        f"({c} | {x}) & (~{c} | {y})",
        f"({c} | {x}) & ({alt_n} | {y})",
        f"({alt} | {x}) & (~{c} | {y})",
    ][middle // 2]
    z5 = ["(~ctrl[0] & p57) | (d1 & in[6])", "(~ctrl[1] & p56) | (d2 & in[7])"][edge & 1]
    z6 = ["(d0 & in[6]) | (d1 & in[7])", "~ctrl[1] & p67"][edge >> 1]
    used = z4 + z5 + z6
    code = [v for v in code if v.split("wire ")[1][:3] in used]
    for i, expr in enumerate([z4, z5, z6, "d0 & in[7]"]):
        code.append(f"    assign z[{i+4}] = {expr};")
    return s[:a] + "\n".join(code) + "\n" + s[b:]


def generate():
    rng = Random(151)
    for _ in range(418):
        k = tuple(
            rng.choice(opts)
            for opts in (
                [0, 1],
                [(1, 2, 0, 3), (2, 1, 3, 0), (1, 2, 3, 0), (2, 1, 0, 3)],
                [0, 4, 4, 4, 5, 6, 7],
                range(4),
                range(12),
                [0, 0, 0, 1, 2],
                range(32),
                [0, 0, 9],
            )
        )
        yield k, build(*k)
