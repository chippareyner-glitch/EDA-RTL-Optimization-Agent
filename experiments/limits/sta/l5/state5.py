"""Three state bits expose accumulation and the final cycle without a counter decode."""

from random import Random
from gray5 import build as gray

CASE = 5


def build(cut, mix, keep, swap, invert, early, code, form, mask, raw):
    v = gray(cut, mix, keep, 0, 0, early, invert, swap, 0)
    v = v.replace("output reg valid_out", "output wire valid_out")
    a = v.index("    reg [1:0] phase;")
    b = v.index("    wire [9:0] prev")
    # Idle 000, bytes one through three 100/110/111, output pulse 001.
    defs = []
    for j, name in enumerate(("more", "pair_done", "tail")):
        neg = "~" if code >> j & 1 else ""
        defs.append(f"    wire {name} = {neg}state[{2-j}];")
    go = ["~valid_out | valid_in", "more | ~tail | valid_in", "valid_in | ~valid_out"][form % 3]
    hold = ["more | (tail & ~valid_in)", "more | ~go", "~(~more & go)"][form // 3]
    v = v[:a] + f"""    // Stored as {{active, at least two bytes, last byte or output pulse}}.
    reg [2:0] state;
{chr(10).join(defs)}
    assign valid_out = tail & ~more;
    wire go = {go};
    wire retain = {hold};
""" + v[b:]
    v = v.replace("phase <= 0;", f"state <= 3'd{code};").replace("            valid_out <= 0;\n", "")
    a = v.index("            phase <= ")
    b = v.index("            data_out <= total;", a)
    v = (
        v[:a]
        + f"""            state <= {{~tail | (~more & valid_in), more & ~tail, pair_done}} ^ 3'd{code};
"""
        + v[b:]
    )
    if raw:
        v = v.replace(
            "    wire [7:0] c;", "    wire [7:0] raw_p = data_in | data_out[7:0];\n    wire [7:0] c;"
        )
    for i in range(1, 7):
        if raw >> i & 1 or mask >> i & 1:
            prop = "raw_p" if raw >> i & 1 else "p"
            # A carry requires an active accumulation. Raw propagation is
            # therefore sufficient even in the presence of a stall.
            expr = f"g[{i}] | ({prop}[{i}] & c[{i}])"
            v = v.replace(f"(g[{i}] | c[{i}]) & p[{i}]", expr)
    return v


def generate():
    rng = Random(764)
    for _ in range(484):
        k = tuple(
            rng.choice(opts)
            for opts in (
                [4, 5, 5, 5, 6],
                [0, 1, 2, 3, 3],
                [8, 9, 12, 12, 13],
                range(4),
                [0, 1, 1],
                [0, 1],
                [0, 0, 0, 1, 2, 3, 4, 5, 6, 7],
                range(9),
                [0, 0, 0, 42, 84, 126],
                [0, 0, 0, 2, 4, 6, 8, 12, 16, 32],
            )
        )
        yield k, build(*k)
    from nearby import neighbors

    center = (6, 2, 13, 3, 1, 1, 0, 2, 0, 6)
    for k in neighbors(
        center,
        (
            range(4, 8),
            range(4),
            range(16),
            range(4),
            range(2),
            range(2),
            range(8),
            range(9),
            (2, 4, 8, 16, 32, 64, 42, 84, 126),
            range(0, 64, 2),
        ),
        240,
        5,
    ):
        yield k, build(*k)
