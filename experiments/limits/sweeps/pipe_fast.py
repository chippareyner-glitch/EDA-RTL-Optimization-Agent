from pipeline import pipe
from explore import product, sweep
import re


def fast(sizes, w, style, keep, stride, kg, prefix=0):
    v = pipe(sizes, w, style, keep, 0, 0)
    for j in (1, 2):
        n = sizes[j]
        prev = f"r{j}"
        cin = f"chunk{j-1}.r{j}[{sizes[j-1]}]"
        step = f"r{j+1} <= ({prev} + ({cin}));"
        assert step in v
        v = v.replace(step, f"r{j+1} <= corrected;")
        a = "(* keep *) " if kg & 1 else ""
        b = "(* keep *) " if kg & 2 else ""
        count = (n + stride - 1) // stride
        extra = f"""            wire [{n}:0] corrected;
            {a}wire [{count-1}:0] group_all;
            {b}wire [{count-1}:0] en;
            genvar m;
            for (m=0;m<{count};m=m+1) begin : increment
                localparam L=m*{stride};
                localparam H=(L+{stride} > {n}) ? {n-1} : L+{stride-1};
                assign group_all[m] = &{prev}[H:L];
                if (m==0) assign en[m] = {cin};
                else assign en[m] = {cin} & (&group_all[m-1:0]);
                assign corrected[H:L] = {prev}[H:L] + en[m];
            end
            assign corrected[{n}] = {prev}[{n}] | ({cin} & (&group_all));
"""
        loc = v.index("            always @(posedge clk)", v.index(f"begin : chunk{j}"))
        v = v[:loc] + extra + v[loc:]
    if prefix:
        v = v.replace("if (i %", "if (i %")
        for j, n in enumerate(sizes):
            pos = v.index("            wire [", v.index("] sum;", v.index(f"begin : chunk{j}")))
            end = v.index("            reg [", pos)
            a = "(* keep *) " if prefix & 1 else ""
            b = "(* keep *) " if prefix & 2 else ""
            c = "(* keep *) " if prefix & 4 else ""
            new = f"""            localparam W = {n}, NG=W/2, D=$clog2(NG);
            wire [W-1:0] g=x & y, p=x {'|' if style==1 else '^'} y;
            wire [NG-1:0] bg [0:D], bp [0:D];
            wire [W:0] carry;
            assign carry[0] = 0;
            genvar i,l;
            for (i=0;i<NG;i=i+1) begin : pair
                {a}wire pair_g=g[2*i+1] | (p[2*i+1] & g[2*i]);
                assign bg[0][i] = pair_g;
                assign bp[0][i] = &p[2*i+1:2*i];
                assign carry[2*i+1]=g[2*i] | (p[2*i] & carry[2*i]);
                assign carry[2*i+2]=bg[D][i];
            end
            for (l=0;l<D;l=l+1) begin : level
                localparam HALF=1<<l;
                for (i=0;i<NG;i=i+1) begin : merge
                    if (i & HALF) begin : hi
                        localparam SRC = i-(i%HALF)-1;
                        {b}wire group_g=bg[l][i] | (bp[l][i] & bg[l][SRC]);
                        {c}wire group_p=bp[l][i] & bp[l][SRC];
                        assign bg[l+1][i]=group_g;
                        assign bp[l+1][i]=group_p;
                    end else begin : lo
                        assign bg[l+1][i]=bg[l][i];
                        assign bp[l+1][i]=bp[l][i];
                    end
                end
            end
            assign sum = {{carry[W],(x ^ y ^ carry[W-1:0])}};
"""
            v = v[:pos] + new + v[end:]
    return v


if __name__ == "__main__":
    groups = [(22, 22, 20), (24, 20, 20), (20, 22, 22), (28, 18, 18), (16, 24, 24)]
    args = [(s, 4, t, 3, b, 3, p) for s, t, b, p in product(groups, [1, 2], [4, 6], [0, 1, 2, 3, 7])]
    sweep(7, "fast", [("_".join(map(str, a[0] + a[1:])), fast(*a)) for a in args])
