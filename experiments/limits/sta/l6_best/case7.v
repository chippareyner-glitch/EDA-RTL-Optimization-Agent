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
        // Five independent local sums, then carry adjustment and output capture.
        // The external latency and enable sequence are unchanged.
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

        begin : chunk0
            wire [13:0] x = adda[13:0], y = addb[13:0];
            wire [14:0] sum;
            wire [13:0] g = x & y, p = x ^ y;
            wire [14:0] carry;
            assign carry[0] = 0;
            genvar i;
            for (i=0;i<14;i=i+1) begin : bit_adder
                if (i % 3 == 2 && i >= 3) begin : group
                    localparam L = i+1-3;
                    wire [3:0] c;
                    assign c[0] = 0;
                    genvar t;
                    for (t=0;t<3;t=t+1) begin : prefix
                        assign c[t+1] = p[L+t] ? c[t] : x[L+t];
                    end
                    (* keep *) wire gg = c[3];
                    wire pg = &p[i:L];
                    assign carry[i+1] = gg | (pg & carry[L]);
                end else begin : simple
                    assign carry[i+1] = p[i] ? carry[i] : x[i];
                end
            end
            assign sum = {carry[14], (x ^ y ^ carry[13:0])};
            reg [14:0] r1;
            reg [13:0] r2, r3;
            wire cout = r1[14];
            always @(posedge clk) begin
                r1 <= sum;
                r2 <= r1[13:0];
                r3 <= r2[13:0];
            end
            assign final_sum[13:0] = r3;
        end

        begin : chunk1
            wire [11:0] x = adda[25:14], y = addb[25:14];
            wire [12:0] sum;
            wire [11:0] g = x & y, p = x ^ y;
            wire [12:0] carry;
            assign carry[0] = 0;
            genvar i;
            for (i=0;i<12;i=i+1) begin : bit_adder
                if (i % 3 == 2 && i >= 3) begin : group
                    localparam L = i+1-3;
                    wire [3:0] c;
                    assign c[0] = 0;
                    genvar t;
                    for (t=0;t<3;t=t+1) begin : prefix
                        assign c[t+1] = p[L+t] ? c[t] : x[L+t];
                    end
                    (* keep *) wire gg = c[3];
                    wire pg = &p[i:L];
                    assign carry[i+1] = gg | (pg & carry[L]);
                end else begin : simple
                    assign carry[i+1] = p[i] ? carry[i] : x[i];
                end
            end
            assign sum = {carry[12], (x ^ y ^ carry[11:0])};
            reg [12:0] r1;
            reg [11:0] r2, r3;
            (* keep *) wire propagate = &r1[11:0];
            wire cout = r1[12] | (propagate & chunk0.cout);
            reg cin;
            always @(posedge clk) cin <= chunk0.cout;
            wire [12:0] corrected;
            wire inc0 = cin;
            wire inc1 = cin & (&r2[0:0]);
            wire inc2 = cin & (&r2[1:0]);
            wire inc3 = cin & (&r2[2:0]);
            wire inc4 = cin & (&r2[3:0]);
            wire inc5 = cin & (&r2[4:0]);
            (* keep *) wire all6 = (&r2[5:0]);
            (* keep *) wire inc6 = all6 & cin;
            wire inc7 = inc6 & (&r2[6:6]);
            wire inc8 = inc6 & (&r2[7:6]);
            wire inc9 = inc6 & (&r2[8:6]);
            wire inc10 = inc6 & (&r2[9:6]);
            (* keep *) wire all11 = (&r2[10:0]);
            (* keep *) wire inc11 = all11 & cin;
            assign corrected[0] = (r2[0] | inc0) & ~inc1;
            assign corrected[1] = (r2[1] | inc1) & ~inc2;
            assign corrected[2] = (r2[2] | inc2) & ~inc3;
            assign corrected[3] = (r2[3] | inc3) & ~inc4;
            assign corrected[4] = (r2[4] | inc4) & ~inc5;
            assign corrected[5] = r2[5] ^ inc5;
            assign corrected[6] = r2[6] ^ inc6;
            assign corrected[7] = r2[7] ^ inc7;
            assign corrected[8] = r2[8] ^ inc8;
            assign corrected[9] = r2[9] ^ inc9;
            assign corrected[10] = r2[10] ^ inc10;
            assign corrected[11] = r2[11] ^ inc11;
            always @(posedge clk) begin
                r1 <= sum;
                r2 <= r1[11:0];
                r3 <= corrected[11:0];
            end
            assign final_sum[25:14] = r3;
        end

        begin : chunk2
            wire [11:0] x = adda[37:26], y = addb[37:26];
            wire [12:0] sum;
            wire [11:0] g = x & y, p = x ^ y;
            wire [12:0] carry;
            assign carry[0] = 0;
            genvar i;
            for (i=0;i<12;i=i+1) begin : bit_adder
                if (i % 3 == 2 && i >= 3) begin : group
                    localparam L = i+1-3;
                    wire [3:0] c;
                    assign c[0] = 0;
                    genvar t;
                    for (t=0;t<3;t=t+1) begin : prefix
                        assign c[t+1] = p[L+t] ? c[t] : x[L+t];
                    end
                    (* keep *) wire gg = c[3];
                    wire pg = &p[i:L];
                    assign carry[i+1] = gg | (pg & carry[L]);
                end else begin : simple
                    assign carry[i+1] = p[i] ? carry[i] : x[i];
                end
            end
            assign sum = {carry[12], (x ^ y ^ carry[11:0])};
            reg [12:0] r1;
            reg [11:0] r2, r3;
            (* keep *) wire propagate = &r1[11:0];
            wire cout = r1[12] | (propagate & chunk1.cout);
            reg cin;
            always @(posedge clk) cin <= chunk1.cout;
            wire [12:0] corrected;
            wire inc0 = cin;
            wire inc1 = cin & (&r2[0:0]);
            wire inc2 = cin & (&r2[1:0]);
            wire inc3 = cin & (&r2[2:0]);
            wire inc4 = cin & (&r2[3:0]);
            wire inc5 = cin & (&r2[4:0]);
            (* keep *) wire all6 = (&r2[5:0]);
            (* keep *) wire inc6 = all6 & cin;
            wire inc7 = inc6 & (&r2[6:6]);
            wire inc8 = inc6 & (&r2[7:6]);
            wire inc9 = inc6 & (&r2[8:6]);
            wire inc10 = inc6 & (&r2[9:6]);
            (* keep *) wire all11 = (&r2[10:0]);
            (* keep *) wire inc11 = all11 & cin;
            assign corrected[0] = (r2[0] | inc0) & ~inc1;
            assign corrected[1] = (r2[1] | inc1) & ~inc2;
            assign corrected[2] = (r2[2] | inc2) & ~inc3;
            assign corrected[3] = (r2[3] | inc3) & ~inc4;
            assign corrected[4] = (r2[4] | inc4) & ~inc5;
            assign corrected[5] = r2[5] ^ inc5;
            assign corrected[6] = r2[6] ^ inc6;
            assign corrected[7] = r2[7] ^ inc7;
            assign corrected[8] = r2[8] ^ inc8;
            assign corrected[9] = r2[9] ^ inc9;
            assign corrected[10] = r2[10] ^ inc10;
            assign corrected[11] = r2[11] ^ inc11;
            always @(posedge clk) begin
                r1 <= sum;
                r2 <= r1[11:0];
                r3 <= corrected[11:0];
            end
            assign final_sum[37:26] = r3;
        end

        begin : chunk3
            wire [12:0] x = adda[50:38], y = addb[50:38];
            wire [13:0] sum;
            wire [12:0] g = x & y, p = x ^ y;
            wire [13:0] carry;
            assign carry[0] = 0;
            genvar i;
            for (i=0;i<13;i=i+1) begin : bit_adder
                if (i % 3 == 2 && i >= 3) begin : group
                    localparam L = i+1-3;
                    wire [3:0] c;
                    assign c[0] = 0;
                    genvar t;
                    for (t=0;t<3;t=t+1) begin : prefix
                        assign c[t+1] = p[L+t] ? c[t] : x[L+t];
                    end
                    (* keep *) wire gg = c[3];
                    wire pg = &p[i:L];
                    assign carry[i+1] = gg | (pg & carry[L]);
                end else begin : simple
                    assign carry[i+1] = p[i] ? carry[i] : x[i];
                end
            end
            assign sum = {carry[13], (x ^ y ^ carry[12:0])};
            reg [13:0] r1;
            reg [12:0] r2, r3;
            (* keep *) wire propagate = &r1[12:0];
            wire cout = r1[13] | (propagate & chunk2.cout);
            reg cin;
            always @(posedge clk) cin <= chunk2.cout;
            wire [13:0] corrected;
            wire inc0 = cin;
            wire inc1 = cin & (&r2[0:0]);
            wire inc2 = cin & (&r2[1:0]);
            wire inc3 = cin & (&r2[2:0]);
            wire inc4 = cin & (&r2[3:0]);
            wire inc5 = cin & (&r2[4:0]);
            (* keep *) wire all6 = (&r2[5:0]);
            (* keep *) wire inc6 = all6 & cin;
            wire inc7 = inc6 & (&r2[6:6]);
            wire inc8 = inc6 & (&r2[7:6]);
            wire inc9 = inc6 & (&r2[8:6]);
            wire inc10 = inc6 & (&r2[9:6]);
            (* keep *) wire all11 = (&r2[10:0]);
            (* keep *) wire inc11 = all11 & cin;
            wire inc12 = inc11 & (&r2[11:11]);
            assign corrected[0] = (r2[0] | inc0) & ~inc1;
            assign corrected[1] = (r2[1] | inc1) & ~inc2;
            assign corrected[2] = (r2[2] | inc2) & ~inc3;
            assign corrected[3] = (r2[3] | inc3) & ~inc4;
            assign corrected[4] = (r2[4] | inc4) & ~inc5;
            assign corrected[5] = r2[5] ^ inc5;
            assign corrected[6] = r2[6] ^ inc6;
            assign corrected[7] = r2[7] ^ inc7;
            assign corrected[8] = r2[8] ^ inc8;
            assign corrected[9] = r2[9] ^ inc9;
            assign corrected[10] = r2[10] ^ inc10;
            assign corrected[11] = (r2[11] | inc11) & ~inc12;
            assign corrected[12] = r2[12] ^ inc12;
            always @(posedge clk) begin
                r1 <= sum;
                r2 <= r1[12:0];
                r3 <= corrected[12:0];
            end
            assign final_sum[50:38] = r3;
        end

        begin : chunk4
            wire [12:0] x = adda[63:51], y = addb[63:51];
            wire [13:0] sum;
            wire [12:0] g = x & y, p = x ^ y;
            wire [13:0] carry;
            assign carry[0] = 0;
            genvar i;
            for (i=0;i<13;i=i+1) begin : bit_adder
                if (i % 3 == 2 && i >= 3) begin : group
                    localparam L = i+1-3;
                    wire [3:0] c;
                    assign c[0] = 0;
                    genvar t;
                    for (t=0;t<3;t=t+1) begin : prefix
                        assign c[t+1] = p[L+t] ? c[t] : x[L+t];
                    end
                    (* keep *) wire gg = c[3];
                    wire pg = &p[i:L];
                    assign carry[i+1] = gg | (pg & carry[L]);
                end else begin : simple
                    assign carry[i+1] = p[i] ? carry[i] : x[i];
                end
            end
            assign sum = {carry[13], (x ^ y ^ carry[12:0])};
            reg [13:0] r1;
            reg [13:0] r2, r3;
            wire cout = r1[13] | ((&r1[12:0]) & chunk3.cout);
            reg cin;
            always @(posedge clk) cin <= chunk3.cout;
            wire [13:0] corrected;
            wire inc0 = cin;
            wire inc1 = cin & (&r2[0:0]);
            wire inc2 = cin & (&r2[1:0]);
            wire inc3 = cin & (&r2[2:0]);
            wire inc4 = cin & (&r2[3:0]);
            wire inc5 = cin & (&r2[4:0]);
            (* keep *) wire all6 = (&r2[5:0]);
            (* keep *) wire inc6 = all6 & cin;
            wire inc7 = inc6 & (&r2[6:6]);
            wire inc8 = inc6 & (&r2[7:6]);
            wire inc9 = inc6 & (&r2[8:6]);
            wire inc10 = inc6 & (&r2[9:6]);
            (* keep *) wire all11 = (&r2[10:0]);
            (* keep *) wire inc11 = all11 & cin;
            wire inc12 = inc11 & (&r2[11:11]);
            wire inc13 = inc11 & (&r2[12:11]);
            assign corrected[0] = (r2[0] | inc0) & ~inc1;
            assign corrected[1] = (r2[1] | inc1) & ~inc2;
            assign corrected[2] = (r2[2] | inc2) & ~inc3;
            assign corrected[3] = (r2[3] | inc3) & ~inc4;
            assign corrected[4] = (r2[4] | inc4) & ~inc5;
            assign corrected[5] = r2[5] ^ inc5;
            assign corrected[6] = r2[6] ^ inc6;
            assign corrected[7] = r2[7] ^ inc7;
            assign corrected[8] = r2[8] ^ inc8;
            assign corrected[9] = r2[9] ^ inc9;
            assign corrected[10] = r2[10] ^ inc10;
            assign corrected[11] = (r2[11] | inc11) & ~inc12;
            assign corrected[12] = r2[12] ^ inc12;
            assign corrected[13] = r2[13] | inc13;
            always @(posedge clk) begin
                r1 <= sum;
                r2 <= r1[13:0];
                r3 <= corrected[13:0];
            end
            assign final_sum[64:51] = r3;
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
