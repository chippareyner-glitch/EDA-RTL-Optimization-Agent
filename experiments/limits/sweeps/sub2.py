from explore import sub, sweep, product


def variant(w, cmpw, flags, hold, cmp):
    s = sub(w, 2, cmpw, flags, 1, 0)
    if hold & 1:
        s = s.replace("wire [M-1:0] p =", "(* keep *) wire [M-1:0] p =")
    if hold & 2:
        s = s.replace("wire [M-1:0] x =", "(* keep *) wire [M-1:0] x =")
    if hold & 4:
        s = s.replace("wire t =", "(* keep *) wire t =")
    if hold & 8:
        s = s.replace("wire [M-1:0] mag =", "(* keep *) wire [M-1:0] mag =")
    if cmp:
        s = s.replace(
            "wire local_gt = A[i:L] > B[i:L];",
            f"""wire [{cmpw}:0] greater;
            assign greater[0] = 0;
            for (j=0; j<{cmpw}; j=j+1) begin : group_compare
                assign greater[j+1] = x[L+j] ? A[L+j] : greater[j];
            end
            wire local_gt = greater[{cmpw}];""",
        )
    return s


if __name__ == "__main__":
    sweep(
        3,
        "sub2",
        [
            ("_".join(map(str, a)), variant(*a))
            for a in product([3, 4, 5, 6, 7], [6, 8, 10], [0], [1, 2, 3, 5, 7, 9, 11, 15], [0, 1])
        ],
    )
