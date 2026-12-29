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
        // 8 independent local sums. Group propagates may be registered
        // alongside the sums. The carry correction retains the original latency.
        reg [2:0] valid;
        reg [64:0] result_q;
        wire [64:0] last_sum;
        wire sample = valid[2];
        wire retain = ~valid[2];
        localparam [64:0] POLARITY = 65'h1ffffffffffffffff;
        (* keep *) wire [64:0] old_value = ~result_q;
        wire [64:0] next_value = last_sum;
        assign result = result_q ^ POLARITY;
        always @(posedge clk or negedge rst_n) begin
            if (!rst_n) begin
                valid <= 0;
                o_en <= 0;
                result_q <= POLARITY;
            end else begin
                valid <= {valid[1:0], i_en};
                o_en <= valid[2];
                result_q <= ~(({65{retain}} & old_value) | ({65{sample}} & next_value));
            end
        end

        begin : chunk0
            wire [7:0] x = adda[7:0], y = addb[7:0];
            wire [8:0] sum;
            wire [7:0] g = x & y, p = x ^ y;
            wire [8:0] carry;
            assign carry[0] = 0;
            genvar i;
            for (i=0;i<8;i=i+1) begin : bit_adder
                localparam [7:0] CUT = 8'h40;
                if (CUT[i]) begin : group
                    localparam L = 4, W = i+1-L;
                    wire [W:0] c;
                    assign c[0] = 0;
                    genvar t;
                    for (t=0;t<W;t=t+1) begin : prefix
                        if (t == 0) assign c[t+1] = g[L+t] | ((x[L+t] | y[L+t]) & c[t]);
                        if (t == 1) assign c[t+1] = g[L+t] | ((x[L+t] | y[L+t]) & c[t]);
                        if (t == 2) assign c[t+1] = g[L+t] | ((x[L+t] | y[L+t]) & c[t]);
                    end
                    (* keep *) wire gg = c[W];
                    (* keep *) wire pg = &p[i:L];
                    assign carry[i+1] = pg ? carry[L] : gg;
                end else begin : simple
                    localparam [7:0] KIND0 = 8'h41;
                    localparam [7:0] KIND1 = 8'h18;
                    localparam [7:0] KIND2 = 8'h20;
                    localparam [7:0] KIND4 = 8'h86;
                    if (KIND0[i]) assign carry[i+1] = p[i] ? carry[i] : x[i];
                    if (KIND1[i]) assign carry[i+1] = g[i] | (p[i] & carry[i]);
                    if (KIND2[i]) assign carry[i+1] = g[i] | ((x[i] | y[i]) & carry[i]);
                    if (KIND4[i]) assign carry[i+1] = (x[i] | y[i]) & (~p[i] | carry[i]);
                end
            end
            assign sum = {carry[8], (x ^ y ^ carry[7:0])};
            reg [8:0] r1;
            reg [7:0] r2, r3;
            wire cout = r1[8];
            always @(posedge clk) begin
                r1 <= sum;
                r2 <= r1[7:0];
                r3 <= r2[7:0];
            end
            assign last_sum[7:0] = r3;
        end

        begin : chunk1
            wire [7:0] x = adda[15:8], y = addb[15:8];
            wire [8:0] sum;
            wire [7:0] g = x & y, p = x ^ y;
            wire [8:0] carry;
            assign carry[0] = 0;
            genvar i;
            for (i=0;i<8;i=i+1) begin : bit_adder
                localparam [7:0] CUT = 8'h40;
                if (CUT[i]) begin : group
                    localparam L = 4, W = i+1-L;
                    wire [W:0] c;
                    assign c[0] = 0;
                    genvar t;
                    for (t=0;t<W;t=t+1) begin : prefix
                        if (t == 0) assign c[t+1] = g[L+t] | ((x[L+t] | y[L+t]) & c[t]);
                        if (t == 1) assign c[t+1] = g[L+t] | ((x[L+t] | y[L+t]) & c[t]);
                        if (t == 2) assign c[t+1] = g[L+t] | ((x[L+t] | y[L+t]) & c[t]);
                    end
                    (* keep *) wire gg = c[W];
                    (* keep *) wire pg = &p[i:L];
                    assign carry[i+1] = pg ? carry[L] : gg;
                end else begin : simple
                    localparam [7:0] KIND0 = 8'h41;
                    localparam [7:0] KIND1 = 8'h18;
                    localparam [7:0] KIND2 = 8'h20;
                    localparam [7:0] KIND4 = 8'h86;
                    if (KIND0[i]) assign carry[i+1] = p[i] ? carry[i] : x[i];
                    if (KIND1[i]) assign carry[i+1] = g[i] | (p[i] & carry[i]);
                    if (KIND2[i]) assign carry[i+1] = g[i] | ((x[i] | y[i]) & carry[i]);
                    if (KIND4[i]) assign carry[i+1] = (x[i] | y[i]) & (~p[i] | carry[i]);
                end
            end
            assign sum = {carry[8], (x ^ y ^ carry[7:0])};
            reg [8:0] r1;
            reg [7:0] r2, r3;
            reg propagate;
            always @(posedge clk) propagate <= &p;
            wire cout = r1[8] | (propagate & chunk0.cout);
            // Apply 1 low correction bits before the second register.
            reg cin;
            wire pass_low = &r1[0:0];
            always @(posedge clk) cin <= chunk0.cout & pass_low;
            wire [8:0] corrected;
            wire [0:0] low_fix;
            assign low_fix[0] = r1[0] ^ chunk0.cout;
            assign corrected[0:0] = r2[0:0];
            wire inc1 = cin;
            assign corrected[1] = r2[1] ^ inc1;
            wire inc2 = cin & (&r2[1:1]);
            assign corrected[2] = r2[2] ^ inc2;
            wire inc3 = cin & (&r2[2:1]);
            assign corrected[3] = r2[3] ^ inc3;
            wire inc4 = cin & (&r2[3:1]);
            assign corrected[4] = r2[4] ^ inc4;
            wire inc5 = cin & (&r2[4:1]);
            assign corrected[5] = r2[5] ^ inc5;
            wire inc6 = cin & (&r2[5:1]);
            assign corrected[6] = r2[6] ^ inc6;
            wire inc7 = cin & (&r2[6:1]);
            assign corrected[7] = r2[7] ^ inc7;
            always @(posedge clk) begin
                r1 <= sum;
                r2 <= {r1[7:1],low_fix};
                r3 <= corrected[7:0];
            end
            assign last_sum[15:8] = r3;
        end

        begin : chunk2
            wire [7:0] x = adda[23:16], y = addb[23:16];
            wire [8:0] sum;
            wire [7:0] g = x & y, p = x ^ y;
            wire [8:0] carry;
            assign carry[0] = 0;
            genvar i;
            for (i=0;i<8;i=i+1) begin : bit_adder
                localparam [7:0] CUT = 8'h40;
                if (CUT[i]) begin : group
                    localparam L = 4, W = i+1-L;
                    wire [W:0] c;
                    assign c[0] = 0;
                    genvar t;
                    for (t=0;t<W;t=t+1) begin : prefix
                        if (t == 0) assign c[t+1] = g[L+t] | ((x[L+t] | y[L+t]) & c[t]);
                        if (t == 1) assign c[t+1] = g[L+t] | ((x[L+t] | y[L+t]) & c[t]);
                        if (t == 2) assign c[t+1] = g[L+t] | ((x[L+t] | y[L+t]) & c[t]);
                    end
                    (* keep *) wire gg = c[W];
                    (* keep *) wire pg = &p[i:L];
                    assign carry[i+1] = pg ? carry[L] : gg;
                end else begin : simple
                    localparam [7:0] KIND0 = 8'h41;
                    localparam [7:0] KIND1 = 8'h18;
                    localparam [7:0] KIND2 = 8'h20;
                    localparam [7:0] KIND4 = 8'h86;
                    if (KIND0[i]) assign carry[i+1] = p[i] ? carry[i] : x[i];
                    if (KIND1[i]) assign carry[i+1] = g[i] | (p[i] & carry[i]);
                    if (KIND2[i]) assign carry[i+1] = g[i] | ((x[i] | y[i]) & carry[i]);
                    if (KIND4[i]) assign carry[i+1] = (x[i] | y[i]) & (~p[i] | carry[i]);
                end
            end
            assign sum = {carry[8], (x ^ y ^ carry[7:0])};
            reg [8:0] r1;
            reg [7:0] r2, r3;
            reg propagate;
            always @(posedge clk) propagate <= &p;
            wire cout = r1[8] | (propagate & chunk1.cout);
            // Apply 1 low correction bits before the second register.
            reg cin;
            wire pass_low = &r1[0:0];
            always @(posedge clk) cin <= chunk1.cout & pass_low;
            wire [8:0] corrected;
            wire [0:0] low_fix;
            assign low_fix[0] = r1[0] ^ chunk1.cout;
            assign corrected[0:0] = r2[0:0];
            wire inc1 = cin;
            assign corrected[1] = r2[1] ^ inc1;
            wire inc2 = cin & (&r2[1:1]);
            assign corrected[2] = r2[2] ^ inc2;
            wire inc3 = cin & (&r2[2:1]);
            assign corrected[3] = r2[3] ^ inc3;
            wire inc4 = cin & (&r2[3:1]);
            assign corrected[4] = r2[4] ^ inc4;
            wire inc5 = cin & (&r2[4:1]);
            assign corrected[5] = r2[5] ^ inc5;
            wire inc6 = cin & (&r2[5:1]);
            assign corrected[6] = r2[6] ^ inc6;
            wire inc7 = cin & (&r2[6:1]);
            assign corrected[7] = r2[7] ^ inc7;
            always @(posedge clk) begin
                r1 <= sum;
                r2 <= {r1[7:1],low_fix};
                r3 <= corrected[7:0];
            end
            assign last_sum[23:16] = r3;
        end

        begin : chunk3
            wire [7:0] x = adda[31:24], y = addb[31:24];
            wire [8:0] sum;
            wire [7:0] g = x & y, p = x ^ y;
            wire [8:0] carry;
            assign carry[0] = 0;
            genvar i;
            for (i=0;i<8;i=i+1) begin : bit_adder
                localparam [7:0] CUT = 8'h40;
                if (CUT[i]) begin : group
                    localparam L = 4, W = i+1-L;
                    wire [W:0] c;
                    assign c[0] = 0;
                    genvar t;
                    for (t=0;t<W;t=t+1) begin : prefix
                        if (t == 0) assign c[t+1] = g[L+t] | ((x[L+t] | y[L+t]) & c[t]);
                        if (t == 1) assign c[t+1] = g[L+t] | ((x[L+t] | y[L+t]) & c[t]);
                        if (t == 2) assign c[t+1] = g[L+t] | ((x[L+t] | y[L+t]) & c[t]);
                    end
                    (* keep *) wire gg = c[W];
                    (* keep *) wire pg = &p[i:L];
                    assign carry[i+1] = pg ? carry[L] : gg;
                end else begin : simple
                    localparam [7:0] KIND0 = 8'h41;
                    localparam [7:0] KIND1 = 8'h18;
                    localparam [7:0] KIND2 = 8'h20;
                    localparam [7:0] KIND4 = 8'h86;
                    if (KIND0[i]) assign carry[i+1] = p[i] ? carry[i] : x[i];
                    if (KIND1[i]) assign carry[i+1] = g[i] | (p[i] & carry[i]);
                    if (KIND2[i]) assign carry[i+1] = g[i] | ((x[i] | y[i]) & carry[i]);
                    if (KIND4[i]) assign carry[i+1] = (x[i] | y[i]) & (~p[i] | carry[i]);
                end
            end
            assign sum = {carry[8], (x ^ y ^ carry[7:0])};
            reg [8:0] r1;
            reg [7:0] r2, r3;
            reg propagate;
            always @(posedge clk) propagate <= &p;
            wire cout = r1[8] | (propagate & chunk2.cout);
            // Apply 1 low correction bits before the second register.
            reg cin;
            wire pass_low = &r1[0:0];
            always @(posedge clk) cin <= chunk2.cout & pass_low;
            wire [8:0] corrected;
            wire [0:0] low_fix;
            assign low_fix[0] = r1[0] ^ chunk2.cout;
            assign corrected[0:0] = r2[0:0];
            wire inc1 = cin;
            assign corrected[1] = r2[1] ^ inc1;
            wire inc2 = cin & (&r2[1:1]);
            assign corrected[2] = r2[2] ^ inc2;
            wire inc3 = cin & (&r2[2:1]);
            assign corrected[3] = r2[3] ^ inc3;
            wire inc4 = cin & (&r2[3:1]);
            assign corrected[4] = r2[4] ^ inc4;
            wire inc5 = cin & (&r2[4:1]);
            assign corrected[5] = r2[5] ^ inc5;
            wire inc6 = cin & (&r2[5:1]);
            assign corrected[6] = r2[6] ^ inc6;
            wire inc7 = cin & (&r2[6:1]);
            assign corrected[7] = r2[7] ^ inc7;
            always @(posedge clk) begin
                r1 <= sum;
                r2 <= {r1[7:1],low_fix};
                r3 <= corrected[7:0];
            end
            assign last_sum[31:24] = r3;
        end

        begin : chunk4
            wire [7:0] x = adda[39:32], y = addb[39:32];
            wire [8:0] sum;
            wire [7:0] g = x & y, p = x ^ y;
            wire [8:0] carry;
            assign carry[0] = 0;
            genvar i;
            for (i=0;i<8;i=i+1) begin : bit_adder
                localparam [7:0] CUT = 8'h40;
                if (CUT[i]) begin : group
                    localparam L = 4, W = i+1-L;
                    wire [W:0] c;
                    assign c[0] = 0;
                    genvar t;
                    for (t=0;t<W;t=t+1) begin : prefix
                        if (t == 0) assign c[t+1] = g[L+t] | ((x[L+t] | y[L+t]) & c[t]);
                        if (t == 1) assign c[t+1] = g[L+t] | ((x[L+t] | y[L+t]) & c[t]);
                        if (t == 2) assign c[t+1] = g[L+t] | ((x[L+t] | y[L+t]) & c[t]);
                    end
                    (* keep *) wire gg = c[W];
                    (* keep *) wire pg = &p[i:L];
                    assign carry[i+1] = pg ? carry[L] : gg;
                end else begin : simple
                    localparam [7:0] KIND0 = 8'h41;
                    localparam [7:0] KIND1 = 8'h18;
                    localparam [7:0] KIND2 = 8'h20;
                    localparam [7:0] KIND4 = 8'h86;
                    if (KIND0[i]) assign carry[i+1] = p[i] ? carry[i] : x[i];
                    if (KIND1[i]) assign carry[i+1] = g[i] | (p[i] & carry[i]);
                    if (KIND2[i]) assign carry[i+1] = g[i] | ((x[i] | y[i]) & carry[i]);
                    if (KIND4[i]) assign carry[i+1] = (x[i] | y[i]) & (~p[i] | carry[i]);
                end
            end
            assign sum = {carry[8], (x ^ y ^ carry[7:0])};
            reg [8:0] r1;
            reg [7:0] r2, r3;
            reg propagate;
            always @(posedge clk) propagate <= &p;
            (* keep *) wire block_g = (chunk4.propagate ? (chunk3.r1[8]) : chunk4.r1[8]);
            (* keep *) wire block_p = chunk4.propagate & chunk3.propagate;
            wire cout = block_g | (block_p & chunk2.cout);
            // Apply 1 low correction bits before the second register.
            reg cin;
            wire pass_low = &r1[0:0];
            always @(posedge clk) cin <= chunk3.cout & pass_low;
            wire [8:0] corrected;
            wire [0:0] low_fix;
            assign low_fix[0] = r1[0] ^ chunk3.cout;
            assign corrected[0:0] = r2[0:0];
            wire inc1 = cin;
            assign corrected[1] = r2[1] ^ inc1;
            wire inc2 = cin & (&r2[1:1]);
            assign corrected[2] = r2[2] ^ inc2;
            wire inc3 = cin & (&r2[2:1]);
            assign corrected[3] = r2[3] ^ inc3;
            wire inc4 = cin & (&r2[3:1]);
            assign corrected[4] = r2[4] ^ inc4;
            wire inc5 = cin & (&r2[4:1]);
            assign corrected[5] = r2[5] ^ inc5;
            wire inc6 = cin & (&r2[5:1]);
            assign corrected[6] = r2[6] ^ inc6;
            wire inc7 = cin & (&r2[6:1]);
            assign corrected[7] = r2[7] ^ inc7;
            always @(posedge clk) begin
                r1 <= sum;
                r2 <= {r1[7:1],low_fix};
                r3 <= corrected[7:0];
            end
            assign last_sum[39:32] = r3;
        end

        begin : chunk5
            wire [7:0] x = adda[47:40], y = addb[47:40];
            wire [8:0] sum;
            wire [7:0] g = x & y, p = x ^ y;
            wire [8:0] carry;
            assign carry[0] = 0;
            genvar i;
            for (i=0;i<8;i=i+1) begin : bit_adder
                localparam [7:0] CUT = 8'h40;
                if (CUT[i]) begin : group
                    localparam L = 4, W = i+1-L;
                    wire [W:0] c;
                    assign c[0] = 0;
                    genvar t;
                    for (t=0;t<W;t=t+1) begin : prefix
                        if (t == 0) assign c[t+1] = g[L+t] | ((x[L+t] | y[L+t]) & c[t]);
                        if (t == 1) assign c[t+1] = g[L+t] | ((x[L+t] | y[L+t]) & c[t]);
                        if (t == 2) assign c[t+1] = g[L+t] | ((x[L+t] | y[L+t]) & c[t]);
                    end
                    (* keep *) wire gg = c[W];
                    (* keep *) wire pg = &p[i:L];
                    assign carry[i+1] = pg ? carry[L] : gg;
                end else begin : simple
                    localparam [7:0] KIND0 = 8'h41;
                    localparam [7:0] KIND1 = 8'h18;
                    localparam [7:0] KIND2 = 8'h20;
                    localparam [7:0] KIND4 = 8'h86;
                    if (KIND0[i]) assign carry[i+1] = p[i] ? carry[i] : x[i];
                    if (KIND1[i]) assign carry[i+1] = g[i] | (p[i] & carry[i]);
                    if (KIND2[i]) assign carry[i+1] = g[i] | ((x[i] | y[i]) & carry[i]);
                    if (KIND4[i]) assign carry[i+1] = (x[i] | y[i]) & (~p[i] | carry[i]);
                end
            end
            assign sum = {carry[8], (x ^ y ^ carry[7:0])};
            reg [8:0] r1;
            reg [7:0] r2, r3;
            wire propagate = &r1[7:0];
            wire cout = r1[8] | (propagate & chunk4.cout);
            // Apply 1 low correction bits before the second register.
            reg cin;
            wire pass_low = &r1[0:0];
            always @(posedge clk) cin <= chunk4.cout & pass_low;
            wire [8:0] corrected;
            wire [0:0] low_fix;
            assign low_fix[0] = r1[0] ^ chunk4.cout;
            assign corrected[0:0] = r2[0:0];
            wire inc1 = cin;
            assign corrected[1] = r2[1] ^ inc1;
            wire inc2 = cin & (&r2[1:1]);
            assign corrected[2] = r2[2] ^ inc2;
            wire inc3 = cin & (&r2[2:1]);
            assign corrected[3] = r2[3] ^ inc3;
            wire inc4 = cin & (&r2[3:1]);
            assign corrected[4] = r2[4] ^ inc4;
            wire inc5 = cin & (&r2[4:1]);
            assign corrected[5] = r2[5] ^ inc5;
            wire inc6 = cin & (&r2[5:1]);
            assign corrected[6] = r2[6] ^ inc6;
            wire inc7 = cin & (&r2[6:1]);
            assign corrected[7] = r2[7] ^ inc7;
            always @(posedge clk) begin
                r1 <= sum;
                r2 <= {r1[7:1],low_fix};
                r3 <= corrected[7:0];
            end
            assign last_sum[47:40] = r3;
        end

        begin : chunk6
            wire [7:0] x = adda[55:48], y = addb[55:48];
            wire [8:0] sum;
            wire [7:0] g = x & y, p = x ^ y;
            wire [8:0] carry;
            assign carry[0] = 0;
            genvar i;
            for (i=0;i<8;i=i+1) begin : bit_adder
                localparam [7:0] CUT = 8'h40;
                if (CUT[i]) begin : group
                    localparam L = 4, W = i+1-L;
                    wire [W:0] c;
                    assign c[0] = 0;
                    genvar t;
                    for (t=0;t<W;t=t+1) begin : prefix
                        if (t == 0) assign c[t+1] = g[L+t] | ((x[L+t] | y[L+t]) & c[t]);
                        if (t == 1) assign c[t+1] = g[L+t] | ((x[L+t] | y[L+t]) & c[t]);
                        if (t == 2) assign c[t+1] = g[L+t] | ((x[L+t] | y[L+t]) & c[t]);
                    end
                    (* keep *) wire gg = c[W];
                    (* keep *) wire pg = &p[i:L];
                    assign carry[i+1] = pg ? carry[L] : gg;
                end else begin : simple
                    localparam [7:0] KIND0 = 8'h41;
                    localparam [7:0] KIND1 = 8'h18;
                    localparam [7:0] KIND2 = 8'h20;
                    localparam [7:0] KIND4 = 8'h86;
                    if (KIND0[i]) assign carry[i+1] = p[i] ? carry[i] : x[i];
                    if (KIND1[i]) assign carry[i+1] = g[i] | (p[i] & carry[i]);
                    if (KIND2[i]) assign carry[i+1] = g[i] | ((x[i] | y[i]) & carry[i]);
                    if (KIND4[i]) assign carry[i+1] = (x[i] | y[i]) & (~p[i] | carry[i]);
                end
            end
            assign sum = {carry[8], (x ^ y ^ carry[7:0])};
            reg [8:0] r1;
            reg [7:0] r2, r3;
            (* keep *) wire propagate = &r1[7:0];
            (* keep *) wire block_g = (chunk6.r1[8] | (chunk6.propagate & chunk5.r1[8]));
            (* keep *) wire block_p = chunk6.propagate & chunk5.propagate;
            wire cout = block_g | (block_p & chunk4.cout);
            reg cin;
            always @(posedge clk) cin <= chunk5.cout;
            wire [8:0] corrected;
            (* keep *) wire enable_hi = &r2[3:0];
            wire inc0 = cin;
            wire inc1 = cin & (&r2[0:0]);
            wire inc2 = cin & (&r2[1:0]);
            wire inc3 = cin & (&r2[2:0]);
            wire inc4 = enable_hi & cin;
            wire inc5 = inc4 & (&r2[4:4]);
            wire inc6 = inc4 & (&r2[5:4]);
            wire inc7 = inc4 & (&r2[6:4]);
            assign corrected[0] = r2[0] ^ inc0;
            assign corrected[1] = r2[1] ^ inc1;
            assign corrected[2] = r2[2] ^ inc2;
            assign corrected[3] = r2[3] ^ inc3;
            assign corrected[4] = r2[4] ^ inc4;
            assign corrected[5] = r2[5] ^ inc5;
            assign corrected[6] = r2[6] ^ inc6;
            assign corrected[7] = r2[7] ^ inc7;
            always @(posedge clk) begin
                r1 <= sum;
                r2 <= r1[7:0];
                r3 <= corrected[7:0];
            end
            assign last_sum[55:48] = r3;
        end

        begin : chunk7
            wire [7:0] x = adda[63:56], y = addb[63:56];
            wire [8:0] sum;
            wire [7:0] g = x & y, p = x ^ y;
            wire [8:0] carry;
            assign carry[0] = 0;
            genvar i;
            for (i=0;i<8;i=i+1) begin : bit_adder
                localparam [7:0] CUT = 8'h40;
                if (CUT[i]) begin : group
                    localparam L = 4, W = i+1-L;
                    wire [W:0] c;
                    assign c[0] = 0;
                    genvar t;
                    for (t=0;t<W;t=t+1) begin : prefix
                        if (t == 0) assign c[t+1] = g[L+t] | ((x[L+t] | y[L+t]) & c[t]);
                        if (t == 1) assign c[t+1] = g[L+t] | ((x[L+t] | y[L+t]) & c[t]);
                        if (t == 2) assign c[t+1] = g[L+t] | ((x[L+t] | y[L+t]) & c[t]);
                    end
                    (* keep *) wire gg = c[W];
                    (* keep *) wire pg = &p[i:L];
                    assign carry[i+1] = pg ? carry[L] : gg;
                end else begin : simple
                    localparam [7:0] KIND0 = 8'h41;
                    localparam [7:0] KIND1 = 8'h18;
                    localparam [7:0] KIND2 = 8'h20;
                    localparam [7:0] KIND4 = 8'h86;
                    if (KIND0[i]) assign carry[i+1] = p[i] ? carry[i] : x[i];
                    if (KIND1[i]) assign carry[i+1] = g[i] | (p[i] & carry[i]);
                    if (KIND2[i]) assign carry[i+1] = g[i] | ((x[i] | y[i]) & carry[i]);
                    if (KIND4[i]) assign carry[i+1] = (x[i] | y[i]) & (~p[i] | carry[i]);
                end
            end
            assign sum = {carry[8], (x ^ y ^ carry[7:0])};
            reg [8:0] r1;
            reg [8:0] r2, r3;
            wire cout = r1[8] | ((&r1[7:0]) & chunk6.cout);
            reg cin;
            always @(posedge clk) cin <= chunk6.cout;
            wire [8:0] corrected;
            (* keep *) wire enable_hi = &r2[3:0];
            wire inc0 = cin;
            wire inc1 = cin & (&r2[0:0]);
            wire inc2 = cin & (&r2[1:0]);
            wire inc3 = cin & (&r2[2:0]);
            (* keep *) wire inc4 = enable_hi & cin;
            wire inc5 = inc4 & (&r2[4:4]);
            wire inc6 = inc4 & (&r2[5:4]);
            wire inc7 = inc4 & (&r2[6:4]);
            (* keep *) wire high_prop = &r2[7:4];
            wire inc8 = high_prop & inc4;
            assign corrected[0] = r2[0] ^ inc0;
            assign corrected[1] = r2[1] ^ inc1;
            assign corrected[2] = r2[2] ^ inc2;
            assign corrected[3] = r2[3] ^ inc3;
            assign corrected[4] = r2[4] ^ inc4;
            assign corrected[5] = r2[5] ^ inc5;
            assign corrected[6] = r2[6] ^ inc6;
            assign corrected[7] = r2[7] ^ inc7;
            assign corrected[8] = r2[8] | inc8;
            always @(posedge clk) begin
                r1 <= sum;
                r2 <= r1[8:0];
                r3 <= corrected[8:0];
            end
            assign last_sum[64:56] = r3;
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
