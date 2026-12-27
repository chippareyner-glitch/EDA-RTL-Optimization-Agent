from explore import sub, product, sweep
from extra_screen import remap


def make(w, cmp, tail, rev, keep):
    v = sub(w, 2, cmp, 0, 1, 0)
    v = v.replace("    wire [M-1:0] u = A ^ {M{same}};\n", "")
    if tail:
        v = v.replace(
            "    wire nonzero = |mag;",
            f"""    localparam CUT = M>{tail} ? M-{tail} : 1;
    // If every preceding sum bit is zero, the carry equals A | B.
    wire [M-1:0] independent = x ^ ((A | B) << 1);
    wire nonzero = |(mag << (M-CUT)) | (|(independent >> CUT));""",
        )
    if rev:
        v = v.replace("wire local_gt = A[i:L] > B[i:L];", "wire local_gt = A[i:L] >= B[i:L];")
    if keep:
        v = v.replace("wire local_gt", "(* keep *) wire local_gt")
    return v


if __name__ == "__main__":
    sweep(
        3,
        "tune_sub",
        [
            ("_".join(map(str, a)), make(*a))
            for a in product(
                [4], [4, 5, 6, 7, 8, 9, 10, 11, 12, 16], [0, 3, 6, 8, 10, 12], range(2), range(2)
            )
        ],
    )
    remap("tune_sub", 3, 0.68)
