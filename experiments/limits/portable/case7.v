module verified_adder_64bit
#(
    parameter DATA_WIDTH = 64,
    parameter STG_WIDTH = 16
)
(
    input clk,
    input rst_n,
    input i_en,
    input [DATA_WIDTH-1:0] adda,
    input [DATA_WIDTH-1:0] addb,
    output [DATA_WIDTH:0] result,
    output reg o_en
);

generate
    if (DATA_WIDTH == 64 && STG_WIDTH == 16) begin : pipeline
        reg [2:0] valid;
        reg [64:0] result_q;
        wire [64:0] final_sum;
        always @(posedge clk or negedge rst_n) begin
            if (!rst_n) begin
                valid <= 0;
                o_en <= 0;
                result_q <= 0;
            end else begin
                valid <= {valid[1:0], i_en};
                o_en <= valid[2];
                if (valid[2]) result_q <= final_sum;
            end
        end
        assign result = result_q;

        // One partial sum per lane, followed by carry transfer and correction.
        // The last register holds on bubbles so result is defined even when o_en is low.
        wire [3:0] cout;
        genvar lane, i, l, m;
        for (lane=0; lane<4; lane=lane+1) begin : lanes
            wire [15:0] x=adda[lane*16+:16], y=addb[lane*16+:16];
            wire [15:0] g=x & y, p=x | y;
            wire [7:0] bg [0:3], bp [0:3];
            wire [16:0] carry;
            assign carry[0] = 0;
            for (i=0;i<8;i=i+1) begin : pair
                wire pair_g=g[2*i+1] | (p[2*i+1] & g[2*i]);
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
                        if (l==0) begin : preserved
                            (* keep *) wire gg=bg[l][i] | (bp[l][i] & bg[l][SRC]);
                            assign bg[l+1][i]=gg;
                        end else assign bg[l+1][i]=bg[l][i] | (bp[l][i] & bg[l][SRC]);
                        if (l==0 && i>1 && i<7) begin : shared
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
            localparam GROUPS = (16+3)/4;
            (* keep *) wire [GROUPS-1:0] group_all, en;
            if (lane==0) begin : low
                assign cout[lane]=r1[16];
                assign corrected=r2;
            end else begin : high
                assign cout[lane]=r1[16] | ((&r1[15:0]) & cout[lane-1]);
                always @(posedge clk) cin <= cout[lane-1];
                for (m=0;m<GROUPS;m=m+1) begin : increment
                    localparam L=m*4;
                    localparam H=L+4>16 ? 15 : L+3;
                    assign group_all[m] = &r2[H:L];
                    if (m==0) assign en[m] = cin;
                    else assign en[m] = cin & (&group_all[m-1:0]);
                    assign corrected[H:L] = r2[H:L] + en[m];
                end
                assign corrected[16] = r2[16] | (cin & (&group_all));
            end
            always @(posedge clk) begin
                r1 <= {carry[16],x ^ y ^ carry[15:0]};
                r2 <= r1;
                r3 <= corrected;
            end
            assign final_sum[lane*16+:16] = r3[15:0];
            if (lane==3) assign final_sum[64] = r3[16];
        end
    end else begin : original_widths
        // Keep the literal slice bounds of the reference for other widths.
        reg stage1;
        reg stage2;
        reg stage3;

        wire [STG_WIDTH-1:0] a1;
        wire [STG_WIDTH-1:0] b1;
        wire [STG_WIDTH-1:0] a2;
        wire [STG_WIDTH-1:0] b2;
        wire [STG_WIDTH-1:0] a3;
        wire [STG_WIDTH-1:0] b3;
        wire [STG_WIDTH-1:0] a4;
        wire [STG_WIDTH-1:0] b4;

        reg [STG_WIDTH-1:0] a2_ff1;
        reg [STG_WIDTH-1:0] b2_ff1;

        reg [STG_WIDTH-1:0] a3_ff1;
        reg [STG_WIDTH-1:0] b3_ff1;
        reg [STG_WIDTH-1:0] a3_ff2;
        reg [STG_WIDTH-1:0] b3_ff2;

        reg [STG_WIDTH-1:0] a4_ff1;
        reg [STG_WIDTH-1:0] b4_ff1;
        reg [STG_WIDTH-1:0] a4_ff2;
        reg [STG_WIDTH-1:0] b4_ff2;
        reg [STG_WIDTH-1:0] a4_ff3;
        reg [STG_WIDTH-1:0] b4_ff3;

        reg c1;
        reg c2;
        reg c3;
        reg c4;

        reg [STG_WIDTH-1:0] s1;
        reg [STG_WIDTH-1:0] s2;
        reg [STG_WIDTH-1:0] s3;
        reg [STG_WIDTH-1:0] s4;

        reg [STG_WIDTH-1:0] s1_ff1;
        reg [STG_WIDTH-1:0] s1_ff2;
        reg [STG_WIDTH-1:0] s1_ff3;

        reg [STG_WIDTH-1:0] s2_ff1;
        reg [STG_WIDTH-1:0] s2_ff2;

        reg [STG_WIDTH-1:0] s3_ff1;

        assign a1 = adda[STG_WIDTH-1:0];
        assign b1 = addb[STG_WIDTH-1:0];
        assign a2 = adda[STG_WIDTH*2-1:16];
        assign b2 = addb[STG_WIDTH*2-1:16];
        assign a3 = adda[STG_WIDTH*3-1:32];
        assign b3 = addb[STG_WIDTH*3-1:32];
        assign a4 = adda[STG_WIDTH*4-1:48];
        assign b4 = addb[STG_WIDTH*4-1:48];

        always @(posedge clk, negedge rst_n) begin
            if (!rst_n) begin
                stage1 <= 1'b0;
                stage2 <= 1'b0;
                stage3 <= 1'b0;
                o_en <= 1'b0;
            end
            else begin
                stage1 <= i_en;
                stage2 <= stage1;
                stage3 <= stage2;
                o_en <= stage3;
            end
        end

        always @(posedge clk, negedge rst_n) begin
            if (!rst_n) begin
                a2_ff1 <= 'd0;
                b2_ff1 <= 'd0;
                a3_ff1 <= 'd0;
                b3_ff1 <= 'd0;
                a3_ff2 <= 'd0;
                b3_ff2 <= 'd0;
                a4_ff1 <= 'd0;
                b4_ff1 <= 'd0;
                a4_ff2 <= 'd0;
                b4_ff2 <= 'd0;
                a4_ff3 <= 'd0;
                b4_ff3 <= 'd0;
            end
            else begin
                a2_ff1 <= a2;
                b2_ff1 <= b2;
                a3_ff1 <= a3;
                b3_ff1 <= b3;
                a3_ff2 <= a3_ff1;
                b3_ff2 <= b3_ff1;
                a4_ff1 <= a4;
                b4_ff1 <= b4;
                a4_ff2 <= a4_ff1;
                b4_ff2<= b4_ff1;
                a4_ff3 <= a4_ff2;
                b4_ff3 <= b4_ff2;
            end
        end

        always @(posedge clk, negedge rst_n) begin
            if (!rst_n) begin
                s1_ff1 <= 'd0;
                s1_ff2 <= 'd0;
                s1_ff3 <= 'd0;
                s2_ff1 <= 'd0;
                s2_ff2 <= 'd0;
                s3_ff1 <= 'd0;
            end
            else begin
                s1_ff1 <= s1;
                s1_ff2 <= s1_ff1;
                s1_ff3 <= s1_ff2;
                s2_ff1 <= s2;
                s2_ff2 <= s2_ff1;
                s3_ff1 <= s3;
            end
        end

        always @(posedge clk, negedge rst_n) begin
            if (!rst_n) begin
                c1 <= 1'b0;
                s1 <= 'd0;
            end
            else if (i_en) begin
                {c1, s1} <= a1 + b1;
            end
            else begin
                c1 <= c1;
                s1 <= s1;
            end
        end

        always @(posedge clk, negedge rst_n) begin
            if (!rst_n) begin
                c2 <= 1'b0;
                s2 <= 'd0;
            end
            else if (stage1) begin
                {c2, s2} <= a2_ff1 + b2_ff1 + c1;
            end
            else begin
                c2 <= c2;
                s2 <= s2;
            end
        end

        always @(posedge clk, negedge rst_n) begin
            if (!rst_n) begin
                c3 <= 1'b0;
                s3 <= 'd0;
            end
            else if (stage2) begin
                {c3, s3} <= a3_ff2 + b3_ff2 + c2;
            end
            else begin
                c3 <= c3;
                s3 <= s3;
            end
        end

        always @(posedge clk, negedge rst_n) begin
            if (!rst_n) begin
                c4 <= 1'b0;
                s4 <= 'd0;
            end
            else if (stage3) begin
                {c4, s4} <= a4_ff3 + b4_ff3 + c3;
            end
            else begin
                c4 <= c4;
                s4 <= s4;
            end
        end

        assign result = {c4, s4, s3_ff1, s2_ff2, s1_ff3};

    end
endgenerate
endmodule
