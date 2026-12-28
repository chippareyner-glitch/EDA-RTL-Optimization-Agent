"""Factor a single read decode per adjacent threshold pair."""

from random import Random
from occupy6 import build as occupancy
from sparse6 import build as encoded

CASE = 6


def build(binary, inv, zero, ctrl, flag, idx, mask, order, flip, pin, hold, gate):
    if binary:
        s = encoded(inv, zero, hold, 0, ctrl & 1, 0, flag, 0, 0)
        selects = ["EMPTY", "(ptr == 2'd1)", "(ptr == 2'd3)", "(ptr == 2'd2)"]
    else:
        s = occupancy(inv, zero, hold, 0, ctrl, idx % 4, idx // 4, 0, 0, flag, 0)
        selects = ["EMPTY", "(levels[0] & ~levels[1])", "(levels[1] & ~levels[2])", "levels[2]"]
    a = s.index("    wire [3:0] word")
    b = s.index("    assign dataOut")
    defs = ""
    terms = []
    for i in order:
        expr = selects[i]
        if mask >> i & 1:
            n = "~" if flip >> i & 1 else ""
            defs += f"    (* keep *) wire rd{i} = {n}{expr};\n"
            expr = f"{n}rd{i}"
        terms.append(f"({{4{{{expr}}}}} & slot{i})")
    if pin:
        k = "(* keep *) " if pin == 2 else ""
        defs += f"    {k}wire [3:0] nl = ~({terms[0]} | {terms[1]});\n"
        defs += f"    {k}wire [3:0] nh = ~({terms[2]} | {terms[3]});\n"
        defs += "    wire [3:0] word = ~(nl & nh);\n"
    else:
        defs += "    wire [3:0] word = " + " |\n                      ".join(terms) + ";\n"
    if gate:
        defs += "    wire [3:0] cleared = dataIn & {4{~Rst}};\n"
    s = s[:a] + defs + s[b:]
    if gate:
        s = s.replace("({4{~Rst}} & dataIn)", "cleared")
        for i in range(1, 4):
            if gate >> i - 1 & 1:
                s = s.replace(f"w{i} ? dataIn", f"w{i} ? cleared")
    return s


def generate():
    r = Random(660)
    for _ in range(638):
        binary = r.choice([0, 0, 0, 1])
        k = (binary,) + tuple(
            r.choice(opt)
            for opt in (
                [0, 0, 0, 2, 3] if not binary else [0, 1, 2, 3, 3],
                [0, 0, 1, 3, 3, 4, 5],
                [0, 1, 1, 1, 2],
                [0, 1, 2, 2, 2, 3],
                [1, 1, 1, 2, 3, 6, 10, 13, r.randrange(16)],
                [0, 2, 4, 6, 6, 6, 6, 7, 14, 15],
                [(0, 1, 2, 3), (0, 2, 1, 3), (0, 3, 1, 2), (3, 2, 1, 0)],
                [0, 0, 0, 2, 4, 6],
                [0, 0, 0, 1, 1, 2],
                [0, 0, 0, 1, 8, 15],
                [0, 0, 0, 0, 3, 7],
            )
        )
        yield k, build(*k)
    from nearby import neighbors

    base = (0, 0, 0, 1, 2, 1, 6, [0, 1, 2, 3], 0, 0, 0, 0)
    for k in neighbors(
        base,
        (
            [],
            range(8),
            range(7),
            range(3),
            range(4),
            range(16),
            range(16),
            [[0, 2, 1, 3], [0, 3, 2, 1], [3, 1, 2, 0]],
            [0, 2, 4, 6],
            range(3),
            range(16),
            range(8),
        ),
        184,
        65,
    ):
        yield k, build(*k)
