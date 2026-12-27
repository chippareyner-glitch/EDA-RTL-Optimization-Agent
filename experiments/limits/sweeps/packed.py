"""Parallel partial sums with delayed correction and sparse prefix barriers."""

from explore import sweep, product
from parallel_sum import parallel


def packed(style, cfg, stride, factor, pair):
    base = parallel((16,) * 4, 3, 2, 3, stride, 3)
    first = base[: base.index("        begin : chunk0")]
    tail = base[base.index("    end else begin : original_widths") :]

    def attr(k):
        return "(* keep *) " if k else ""

    ctrl = ["(l<2)", "(l==0)", "(l==1)", "(l==2)", "(l>=1)", "(l>=0)"][cfg % 6]
    inc = f"""                localparam L=m*{stride};
                localparam H=L+{stride}>16 ? 15 : L+{stride-1};
                assign group_all[m] = &r2[H:L];
                if (m==0) assign en[m] = cin;
                else assign en[m] = cin & (&group_all[m-1:0]);
                assign corrected[H:L] = r2[H:L] + en[m];"""
    return first + f"""
        // One partial sum per lane, followed by carry transfer and correction.
        // The last register holds on bubbles so result is defined even when o_en is low.
        wire [3:0] cout;
        genvar lane, i, l, m;
        for (lane=0; lane<4; lane=lane+1) begin : lanes
            wire [15:0] x=adda[lane*16+:16], y=addb[lane*16+:16];
            wire [15:0] g=x & y, p=x {'|' if style else '^'} y;
            wire [7:0] bg [0:3], bp [0:3];
            wire [16:0] carry;
            assign carry[0] = 0;
            for (i=0;i<8;i=i+1) begin : pair
                {attr(pair)}wire pair_g=g[2*i+1] | (p[2*i+1] & g[2*i]);
                assign bg[0][i] = pair_g;
                assign bp[0][i] = &p[2*i+1:2*i];
                assign carry[2*i+1]=g[2*i] | (p[2*i] & carry[2*i]);
                assign carry[2*i+2]=bg[3][i];
            end
            for (l=0;l<3;l=l+1) begin : level
                localparam HALF=1<<l;
                for (i=0;i<8;i=i+1) begin : merge
                    if (i & HALF) begin : hi
                        localparam SRC = i-(i%HALF)-1;
                        if {ctrl} begin : preserved
                            (* keep *) wire gg=bg[l][i] | (bp[l][i] & bg[l][SRC]);
                            assign bg[l+1][i]=gg;
                        end else assign bg[l+1][i]=bg[l][i] | (bp[l][i] & bg[l][SRC]);
                        if (l=={factor} && i>1 && i<7) begin : shared
                            (* keep *) wire gp=bp[l][i] & bp[l][SRC];
                            assign bp[l+1][i]=gp;
                        end else assign bp[l+1][i]=bp[l][i] & bp[l][SRC];
                    end else begin : lo
                        assign bg[l+1][i]=bg[l][i];
                        assign bp[l+1][i]=bp[l][i];
                    end
                end
            end
            reg [16:0] r1, r2, r3;
            reg cin;
            wire [16:0] corrected;
            localparam GROUPS = (16+{stride-1})/{stride};
            (* keep *) wire [GROUPS-1:0] group_all, en;
            if (lane==0) begin : low
                assign cout[lane]=r1[16];
                assign corrected=r2;
            end else begin : high
                assign cout[lane]=r1[16] | ((&r1[15:0]) & cout[lane-1]);
                always @(posedge clk) cin <= cout[lane-1];
                for (m=0;m<GROUPS;m=m+1) begin : increment
{inc}
                end
                assign corrected[16] = r2[16] | (cin & (&group_all));
            end
            always @(posedge clk) begin
                r1 <= {{carry[16],x ^ y ^ carry[15:0]}};
                r2 <= r1;
                r3 <= corrected;
            end
            assign final_sum[lane*16+:16] = r3[15:0];
            if (lane==3) assign final_sum[64] = r3[16];
        end
""" + tail


if __name__ == "__main__":
    sweep(
        7,
        "packed",
        [
            ("_".join(map(str, a)), packed(*a))
            for a in product([1, 0], range(6), [4, 5], [-1, 0, 1], [1, 0])
        ],
    )
