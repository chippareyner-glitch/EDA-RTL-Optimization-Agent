"""Generate both block carries and a last-differing-bit comparator."""

from explore import product, sweep, sub


def new(w, cmp, zero, fold, form):
    v = sub(w, 2, cmp, 0, 1, 0)
    v = v.replace(
        "wire local_gt = A[i:L] > B[i:L];",
        f"""wire [{cmp}:0] local_cmp;
            assign local_cmp[0] = A[L];
            for (j=0; j<{cmp}; j=j+1) begin : differing
                assign local_cmp[j+1] = x[L+j] ? A[L+j] : local_cmp[j];
            end
            wire local_gt = local_cmp[{cmp}];""",
    )
    if fold:
        # Last block only needs the generate bit when at least one p is false.
        v = v.replace("assign chain[0] = 1'b0;", "assign chain[0] = B[L];")
        v = v.replace("t | ((&p[H:L]) & k[L])", "(&p[H:L]) ? k[L] : t")
    if form:
        v = v.replace("(&p[H:L])", "(same ? ~|x[H:L] : &x[H:L])")
    if zero:
        v = v.replace(
            "wire nonzero = |mag;",
            f"""localparam CUT = M>{zero} ? M-{zero} : 1;
    wire [M-1:0] independent = x ^ ((A | B) << 1);
    wire nonzero = |(mag << (M-CUT)) | (|(independent >> CUT));""",
        )
    return v


if __name__ == "__main__":
    sweep(
        3,
        "sub3",
        [
            ("_".join(map(str, a)), new(*a))
            for a in product([3, 4, 5, 6], [5, 6, 7, 8, 9], [0, 5, 9, 13], range(2), range(2))
        ],
    )
