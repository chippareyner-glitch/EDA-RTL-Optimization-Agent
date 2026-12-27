"""Tapered carry groups and a separate zero test for the late sum bits."""

from itertools import product
from random import Random
from sub_groups import build as grouped

CASE = 3
PARTS = [
    (3, 4, 5, 6, 5, 4, 3),
    (4, 5, 6, 6, 5, 4),
    (3, 5, 6, 7, 5, 4),
    (3, 6, 7, 6, 5, 3),
    (3, 4, 6, 7, 6, 4),
    (4, 6, 7, 6, 4, 3),
    (4, 5, 6, 7, 5, 3),
    (3, 5, 6, 6, 5, 3, 2),
    (3, 5, 7, 8, 5, 2),
    (4, 6, 8, 7, 5),
    (4, 5, 5, 5, 5, 4, 2),
    (2, 4, 6, 6, 5, 4, 3),
    (4, 4, 4, 4, 4, 4, 4, 2),
    (3, 5, 5, 5, 5, 4, 3),
    (2, 5, 7, 7, 5, 4),
]


def build(shape, mode, operand, cmp, early, keep):
    sizes = PARTS[shape]
    assert sum(sizes) == 30
    v = grouped(4, cmp, 1, 0, 4 if operand else 0)
    a = v.index("    for (i=0; i<M-1;")
    b = v.index("    wire [M-1:0] mag")
    bit = "A" if operand else "B"
    code = ["    if (M == 31) begin : tapered"]

    def k(n):
        return "(* keep *) " if keep & n else ""

    lo = 0
    for ix, n in enumerate(sizes):
        end = lo + n
        code.append(f"""        begin : chunk{ix}
            localparam L = {lo}, H = {end-1};
            for (i=L; i<H; i=i+1) begin : ripple
                assign k[i+1] = p[i] ? k[i] : {bit}[i];
            end""")
        if ix == 0 or n < 3:
            code.append(f"            assign k[H+1] = p[H] ? k[H] : {bit}[H];")
        else:
            # With a pure mux bypass, the local chain's seed is immaterial.
            seed = [f"{bit}[L]", "1'b0", "1'b1", "1'b1" if ix % 2 else "1'b0"][mode]
            expr = [
                f"pass ? k[L] : local_k[{n}]",
                f"local_k[{n}] | (pass & k[L])",
                f"local_k[{n}] & (~pass | k[L])",
            ][mode if mode < 3 else 2 if ix % 2 else 1]
            code.append(f"""            wire [{n}:0] local_k;
            assign local_k[0] = {seed};
            for (j=0; j<{n}; j=j+1) begin : local_bit
                assign local_k[j+1] = p[L+j] ? local_k[j] : {bit}[L+j];
            end
            {k(1)}wire pass = &p[H:L];
            {k(2)}wire next_k = {expr};
            assign k[H+1] = next_k;""")
        code.append("        end")
        lo = end
    code.append(f"""    end else begin : other_widths
        for (i=0; i<M-1; i=i+1) begin : ripple
            assign k[i+1] = p[i] ? k[i] : {bit}[i];
        end
    end""")
    v = v[:a] + "\n".join(code) + "\n" + v[b:]
    if early:
        v = v.replace(
            "    wire nonzero = |mag;",
            f"""    // With zero sum in bit i, the add carry into i+1 equals A[i] | B[i].
    // This check is used only when the two signs differ.
    localparam CUT = M>{early} ? M-{early} : 1;
    wire [M-1:0] independent = x ^ ((A | B) << 1);
    wire nonzero = |(mag << (M-CUT)) | (|(independent >> CUT));""",
        )
    return v


def generate():
    pool = list(
        product(
            range(len(PARTS)),
            [0, 0, 0, 1, 2, 3],
            [0, 1],
            [40, 40, 14, 10, 8],
            [0, 0, 1, 2, 4],
            [0, 1, 2, 3],
        )
    )
    for k in Random(113).sample(pool, 360):
        yield k, build(*k)
