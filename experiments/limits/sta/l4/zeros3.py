"""Reduce low sum bits early while the last carry group is still propagating."""

from random import Random
from balance3 import build as balance

CASE = 3


def build(w, start, cut, choice, hold, adjust, zeros, cmp, style):
    s = balance(w, start, cut, 0, choice, hold, adjust)
    if cmp:
        # Fall back to the generic comparison at narrow widths.
        s = s.replace(
            "    wire [M:0] gt;",
            f"""    localparam MID = CUT>{cmp} ? CUT-{cmp} : 0;
    wire [M:0] gt;""",
        ).replace("if (i==CUT)", "if (i==CUT || (MID>0 && i==MID))")
        s = s.replace(
            "    wire greater = (|(p >> CUT)) ? gt[M] : gt[CUT];",
            """    wire any_middle = |((p << (M-CUT)) >> (M-CUT+MID));
    wire lower_gt = any_middle ? gt[CUT] : gt[MID];
    wire greater = (|(p >> CUT)) ? gt[M] : lower_gt;""",
        )
    parts = [f"    localparam Z{j} = M>{z} ? M-{z} : 1;" for j, z in enumerate(zeros)]
    for j, z in enumerate(zeros):
        attr = "(* keep *) " if style & 1 or j == 0 else ""
        rhs = f"mag << (M-Z{j})"
        if j:
            rhs = f"({rhs}) >> (M-Z{j}+Z{j-1})"
        parts.append(f"    {attr}wire nz{j} = |({rhs});")
    rest = f"(mag >> Z{len(zeros)-1})"
    nz = " | ".join([f"nz{i}" for i in range(len(zeros))] + ["(|" + rest + ")"])
    if style & 2:
        parts.append("    wire lower_nz = " + " | ".join(f"nz{i}" for i in range(len(zeros))) + ";")
        parts.append(f"    wire negative = (sa ~^ greater) & (lower_nz | (|{rest}));")
        parts.append("    assign c = {same ? sa : negative, mag};")
    else:
        parts.append(f"    wire nonzero = {nz};")
        parts.append("    assign c = {same ? sa : ((sa ~^ greater) & nonzero), mag};")
    return s[: s.index("    wire nonzero =")] + "\n".join(parts) + "\nendmodule\n"


def generate():
    rng = Random(374)
    for _ in range(468):
        cut = rng.choice([12, 13, 14, 15, 16, 16, 17])
        k = (
            rng.choice([4, 4, 5, 5, 5, 6]),
            rng.randrange(5),
            cut,
            rng.choice([0, 1, 1, 1]),
            rng.choice([0, 1, 1, 3]),
            rng.choice([0, 1, 1, 2]),
            rng.choice(
                [
                    [3],
                    [4],
                    [5],
                    [6],
                    [8],
                    [10],
                    [12],
                    [15],
                    [16],
                    [13, 5],
                    [14, 4],
                    [17, 10, 4],
                    [16, 8, 3],
                    [20, 12, 5],
                ]
            ),
            rng.choice([0, 0, 0, 7, 8, 9]),
            rng.randrange(4),
        )
        yield k, build(*k)
