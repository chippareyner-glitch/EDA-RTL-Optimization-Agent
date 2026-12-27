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

        begin : chunk0
            wire [15:0] x = adda[15:0], y = addb[15:0];
            wire [16:0] sum;
            wire [15:0] g = x & y, p = x ^ y;
            wire [16:0] carry;
            assign carry[0] = 0;
            genvar i;
            for (i=0;i<16;i=i+1) begin : bit_adder
                if (i % 3 == 2 && i >= 3) begin : group
                    localparam L = i+1-3;
                    wire [3:0] c;
                    assign c[0] = 0;
                    genvar t;
                    for (t=0;t<3;t=t+1) begin : prefix
                        assign c[t+1] = g[L+t] | (p[L+t] & c[t]);
                    end
                    (* keep *) wire gg = c[3];
                    (* keep *) wire pg = &p[i:L];
                    assign carry[i+1] = gg | (pg & carry[L]);
                end else begin : simple
                    assign carry[i+1] = g[i] | (p[i] & carry[i]);
                end
            end
            assign sum = {carry[16], (x ^ y ^ carry[15:0])};
            reg [16:0] r1;
            reg [15:0] r2, r3;
            wire cout = r1[16];
            always @(posedge clk) begin
                r1 <= sum;
                r2 <= r1[15:0];
                r3 <= r2[15:0];
            end
            assign final_sum[15:0] = r3;
        end

        begin : chunk1
            wire [15:0] x = adda[31:16], y = addb[31:16];
            wire [16:0] sum;
            wire [15:0] g = x & y, p = x ^ y;
            wire [16:0] carry;
            assign carry[0] = 0;
            genvar i;
            for (i=0;i<16;i=i+1) begin : bit_adder
                if (i % 3 == 2 && i >= 3) begin : group
                    localparam L = i+1-3;
                    wire [3:0] c;
                    assign c[0] = 0;
                    genvar t;
                    for (t=0;t<3;t=t+1) begin : prefix
                        assign c[t+1] = g[L+t] | (p[L+t] & c[t]);
                    end
                    (* keep *) wire gg = c[3];
                    (* keep *) wire pg = &p[i:L];
                    assign carry[i+1] = gg | (pg & carry[L]);
                end else begin : simple
                    assign carry[i+1] = g[i] | (p[i] & carry[i]);
                end
            end
            assign sum = {carry[16], (x ^ y ^ carry[15:0])};
            reg [16:0] r1;
            reg [15:0] r2, r3;
            wire cout = r1[16] | ((&r1[15:0]) & chunk0.cout);
            reg cin;
            always @(posedge clk) cin <= chunk0.cout;
            wire [16:0] corrected;
            (* keep *) wire [3:0] group_all;
            (* keep *) wire [3:0] en;
            genvar m;
            for (m=0;m<4;m=m+1) begin : increment
                    localparam L=m*4;
                    localparam H=L+4>16 ? 15 : L+3;
                    assign group_all[m] = &r2[H:L];
                    if (m==0) assign en[m] = cin;
                    else assign en[m] = cin & (&group_all[m-1:0]);
                    assign corrected[H:L] = r2[H:L] + en[m];
                end
                always @(posedge clk) begin
                    r1 <= sum;
                    r2 <= r1[15:0];
                    r3 <= corrected[15:0];
                end
                assign final_sum[31:16] = r3;
            end

            begin : chunk2
                wire [15:0] x = adda[47:32], y = addb[47:32];
                wire [16:0] sum;
                wire [15:0] g = x & y, p = x ^ y;
                wire [16:0] carry;
                assign carry[0] = 0;
                genvar i;
                for (i=0;i<16;i=i+1) begin : bit_adder
                    if (i % 3 == 2 && i >= 3) begin : group
                        localparam L = i+1-3;
                        wire [3:0] c;
                        assign c[0] = 0;
                        genvar t;
                        for (t=0;t<3;t=t+1) begin : prefix
                            assign c[t+1] = g[L+t] | (p[L+t] & c[t]);
                        end
                        (* keep *) wire gg = c[3];
                        (* keep *) wire pg = &p[i:L];
                        assign carry[i+1] = gg | (pg & carry[L]);
                end else begin : simple
                    assign carry[i+1] = g[i] | (p[i] & carry[i]);
                end
            end
            assign sum = {carry[16], (x ^ y ^ carry[15:0])};
            reg [16:0] r1;
            reg [15:0] r2, r3;
            wire cout = r1[16] | ((&r1[15:0]) & chunk1.cout);
            reg cin;
            always @(posedge clk) cin <= chunk1.cout;
            wire [16:0] corrected;
            (* keep *) wire [3:0] group_all;
            (* keep *) wire [3:0] en;
            genvar m;
            for (m=0;m<4;m=m+1) begin : increment
                    localparam L=m*4;
                    localparam H=L+4>16 ? 15 : L+3;
                    assign group_all[m] = &r2[H:L];
                    if (m==0) assign en[m] = cin;
                    else assign en[m] = cin & (&group_all[m-1:0]);
                    assign corrected[H:L] = r2[H:L] + en[m];
                end
                always @(posedge clk) begin
                    r1 <= sum;
                    r2 <= r1[15:0];
                    r3 <= corrected[15:0];
                end
                assign final_sum[47:32] = r3;
            end

            begin : chunk3
                wire [15:0] x = adda[63:48], y = addb[63:48];
                wire [16:0] sum;
                wire [15:0] g = x & y, p = x ^ y;
                wire [16:0] carry;
                assign carry[0] = 0;
                genvar i;
                for (i=0;i<16;i=i+1) begin : bit_adder
                    if (i % 3 == 2 && i >= 3) begin : group
                        localparam L = i+1-3;
                        wire [3:0] c;
                        assign c[0] = 0;
                        genvar t;
                        for (t=0;t<3;t=t+1) begin : prefix
                            assign c[t+1] = g[L+t] | (p[L+t] & c[t]);
                        end
                        (* keep *) wire gg = c[3];
                        (* keep *) wire pg = &p[i:L];
                        assign carry[i+1] = gg | (pg & carry[L]);
                end else begin : simple
                    assign carry[i+1] = g[i] | (p[i] & carry[i]);
                end
            end
            assign sum = {carry[16], (x ^ y ^ carry[15:0])};
            reg [16:0] r1;
            reg [16:0] r2, r3;
            wire cout = r1[16] | ((&r1[15:0]) & chunk2.cout);
            reg cin;
            always @(posedge clk) cin <= chunk2.cout;
            wire [16:0] corrected;
            (* keep *) wire [3:0] group_all;
            (* keep *) wire [3:0] en;
            genvar m;
            for (m=0;m<4;m=m+1) begin : increment
                localparam L=m*4;
                localparam H=L+4>16 ? 15 : L+3;
                assign group_all[m] = &r2[H:L];
                if (m==0) assign en[m] = cin;
                else assign en[m] = cin & (&group_all[m-1:0]);
                assign corrected[H:L] = r2[H:L] + en[m];
            end
            assign corrected[16] = r2[16] | (cin & (&group_all));
            always @(posedge clk) begin
                r1 <= sum;
                r2 <= r1[16:0];
                r3 <= corrected[16:0];
            end
            assign final_sum[64:48] = r3;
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
