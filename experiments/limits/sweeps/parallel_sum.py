from pipeline import pipe
from explore import sweep, product


def parallel(sizes, w, style, keep, stride, kg):
    v = pipe(sizes, w, style, keep, 0, 0)
    for j, n in enumerate(sizes):
        start = v.index("            reg [", v.index(f"begin : chunk{j}"))
        end = v.index("        end\n", v.index("assign final_sum", start))
        lo = sum(sizes[:j])
        width = n + int(j == len(sizes) - 1)
        carry = "r1[" + str(n) + "]"
        if j:
            carry += f" | ((&r1[{n-1}:0]) & chunk{j-1}.cout)"
        block = f"""            reg [{n}:0] r1;
            reg [{width-1}:0] r2, r3;
            wire cout = {carry};
"""
        if j:
            a = "(* keep *) " if kg & 1 else ""
            b = "(* keep *) " if kg & 2 else ""
            groups = (n + stride - 1) // stride
            block += f"""            reg cin;
            always @(posedge clk) cin <= chunk{j-1}.cout;
            wire [{n}:0] corrected;
            {a}wire [{groups-1}:0] group_all;
            {b}wire [{groups-1}:0] en;
            genvar m;
            for (m=0;m<{groups};m=m+1) begin : increment
                localparam L=m*{stride};
                localparam H=L+{stride}>{n} ? {n-1} : L+{stride-1};
                assign group_all[m] = &r2[H:L];
                if (m==0) assign en[m] = cin;
                else assign en[m] = cin & (&group_all[m-1:0]);
                assign corrected[H:L] = r2[H:L] + en[m];
            end
"""
            if width > n:
                block += f"            assign corrected[{n}] = r2[{n}] | (cin & (&group_all));\n"
        block += f"""            always @(posedge clk) begin
                r1 <= sum;
                r2 <= r1[{width-1}:0];
                r3 <= {'corrected' if j else 'r2'}[{width-1}:0];
            end
            assign final_sum[{lo+width-1}:{lo}] = r3;
"""
        v = v[:start] + block + v[end:]
    return v


if __name__ == "__main__":
    sizes = [(16, 16, 16, 16), (19, 15, 15, 15), (18, 16, 16, 14), (18, 18, 14, 14), (20, 22, 22)]
    sweep(
        7,
        "parallel",
        [
            ("_".join(map(str, a[0] + a[1:])), parallel(*a))
            for a in product(sizes, [3, 4, 5, 6], [1, 2], [1, 3], [4, 6], [3])
        ],
    )
