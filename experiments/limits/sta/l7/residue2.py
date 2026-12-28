"""Factor the residue test and directed-mode decision into separate carry inputs."""

from random import Random
from overlap2 import build as overlap

CASE = 2


def build(a, b, cut, mode, part, keep, style, top, low):
    s = overlap(a, b, 0, 0, 7, cut, 1, 10, 2)
    u = s.index("    wire advance =")
    v = s.index("    wire [DAT_WIDTH-1:0] y")
    k = lambda j: "(* keep *) " if keep >> j & 1 else ""
    # The undirected modes require r. For the two directed modes r | s suffices.
    f, g = [
        ("m1 ? (m0 ^ sign_i) : (r & ~m0)", "r | s"),
        ("m1 ? (m0 ^ sign_i) : ~m0", "r | (s & m1)"),
        ("(m1 & (m0 ^ sign_i)) | (~m1 & ~m0)", "r | (m1 & s)"),
        ("m1 ? (m0 ^ sign_i) : ~m0", "(r | s) & (m1 | r)"),
        ("m0 ? (m1 & ~sign_i) : (~m1 | sign_i)", "r | (s & m1)"),
        ("m0 ? (m1 & ~sign_i) : (m1 ? sign_i : r)", "r | s"),
        ("m1 ? (m0 ^ sign_i) : (r & ~m0)", "m1 ? (r | s) : r"),
        ("~m1 | (m0 ^ sign_i)", "(m1 | ~m0) & (r | (m1 & s))"),
    ][mode]
    head = f"""    {k(0)}wire directed = {f};
    {k(1)}wire residue = {g};
    wire advance = residue & directed;
    wire up = advance & (m2 | m1 | s | x[0]);
"""
    s = s[:u] + head + s[v:]
    u = s.index("        wire first =")
    v = s.index("        wire c1 =", u)
    first = ["x[0] & advance", "early & directed", "(x[0] & directed) & residue"][low]
    defs = f"""        {k(2)}wire early = x[0] & residue;
        {k(3)}wire first = {first};
"""
    s = s[:u] + defs + s[v:]
    for j, start in enumerate([a, b]):
        trunk = f"prop{start}"
        if part >> j & 1:
            expr = [
                f"(early & {trunk}) & directed",
                f"(directed & {trunk}) & early",
                f"directed & (residue & x[0] & {trunk})",
                f"advance & (x[0] & {trunk})",
            ][style]
            s = s.replace(f"first & {trunk};", expr + ";")
    if top & 1:
        s = s.replace(f"wire prop{b} = prop{a} & (&x[{b-1}:{a}]);", f"wire prop{b} = &x[{b-1}:1];")
    if top & 2:
        s = s.replace("(* keep *) wire prop", "wire prop")
    if top & 4:
        s = s.replace("wire shared =", "(* keep *) wire shared =")
    return s


def generate():
    r = Random(728)
    for _ in range(566):
        a = r.choice([6, 7, 8, 8, 8, 8, 9])
        k = (
            a,
            r.choice([14, 15, 15, 15, 16, 17, 18]),
            r.choice([4, 5, min(6, a - 1)]),
            r.randrange(8),
            r.choice([1, 2, 3, 3]),
            r.choice([0, 0, 0, 3, 4, 5, 6, 7, 12, 15]),
            r.randrange(4),
            r.choice([0, 0, 0, 0, 1, 2, 4]),
            r.randrange(3),
        )
        yield k, build(*k)
