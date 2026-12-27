module div_16bit (
    input logic [15:0] A, input logic [7:0] B,
    output logic [15:0] result, output logic [15:0] odd
);
    // Compare strictly with B using cin=0. Subtraction uses cin=1.
    // Keep just eight bits of each remainder, even on overflow.
    wire [7:0] bn = ~B;
    wire [7:0] rem [0:9];
    wire [8:0] q;
    assign rem[9] = {1'b0,A[15:9]};
    generate

    begin : stage8
        wire [7:0] x = {rem[9][6:0], A[8]};
        wire [7:0] g = x & bn, p = x | bn;
        wire [8:0] c, d;
        wire [7:0] delta;
        assign c[0] = 1'b1;
        assign d[0] = 0;
        genvar i;
        for (i=0; i<8; i=i+1) begin : bit_carry
            assign delta[i] = bn[i] ^ c[i];
            assign c[i+1] = delta[i] ? x[i] : bn[i];
            assign d[i+1] = (x[i] ^ B[i]) ? x[i] : d[i];
        end
        wire [8:7] high;
        assign high[7] = 0;
        for (i=7; i<8; i=i+1) begin : high_carry
            assign high[i+1] = (x[i] ^ B[i]) ? x[i] : high[i];
        end
        wire low = d[7];
        (* keep *) wire gh = high[8];
        (* keep *) wire ph = ~|(x[7:7] ^ B[7:7]);
        (* keep *) wire take = rem[9][7] | gh | (ph & low);
        assign q[8] = take;
        assign rem[8] = x ^ ({8{take}} & delta);
    end

    begin : stage7
        wire [7:0] x = {rem[8][6:0], A[7]};
        wire [7:0] g = x & bn, p = x | bn;
        wire [8:0] c, d;
        wire [7:0] delta;
        assign c[0] = 1'b1;
        assign d[0] = 0;
        genvar i;
        for (i=0; i<8; i=i+1) begin : bit_carry
            assign delta[i] = bn[i] ^ c[i];
            assign c[i+1] = delta[i] ? x[i] : bn[i];
            assign d[i+1] = (x[i] ^ B[i]) ? x[i] : d[i];
        end
        wire [8:6] high;
        assign high[6] = 0;
        for (i=6; i<8; i=i+1) begin : high_carry
            assign high[i+1] = g[i] | (p[i] & high[i]);
        end
        wire low = d[6];
        wire gh = high[8];
        wire ph = ~|(x[7:6] ^ B[7:6]);
        (* keep *) wire take = rem[8][7] | gh | (ph & low);
        assign q[7] = take;
        assign rem[7] = x ^ ({8{take}} & delta);
    end

    begin : stage6
        wire [7:0] x = {rem[7][6:0], A[6]};
        wire [7:0] g = x & bn, p = x | bn;
        wire [8:0] c, d;
        wire [7:0] delta;
        assign c[0] = 1'b1;
        assign d[0] = 0;
        genvar i;
        for (i=0; i<8; i=i+1) begin : bit_carry
            assign delta[i] = bn[i] ^ c[i];
            assign c[i+1] = delta[i] ? x[i] : bn[i];
            assign d[i+1] = (x[i] ^ B[i]) ? x[i] : d[i];
        end
        wire [8:6] high;
        assign high[6] = 0;
        for (i=6; i<8; i=i+1) begin : high_carry
            assign high[i+1] = g[i] | (p[i] & high[i]);
        end
        wire low = d[6];
        wire gh = high[8];
        wire ph = ~|(x[7:6] ^ B[7:6]);
        (* keep *) wire take = rem[7][7] | gh | (ph & low);
        assign q[6] = take;
        assign rem[6] = x ^ ({8{take}} & delta);
    end

    begin : stage5
        wire [7:0] x = {rem[6][6:0], A[5]};
        wire [7:0] g = x & bn, p = x | bn;
        wire [8:0] c, d;
        wire [7:0] delta;
        assign c[0] = 1'b1;
        assign d[0] = 0;
        genvar i;
        for (i=0; i<8; i=i+1) begin : bit_carry
            assign delta[i] = bn[i] ^ c[i];
            assign c[i+1] = delta[i] ? x[i] : bn[i];
            assign d[i+1] = (x[i] ^ B[i]) ? x[i] : d[i];
        end
        wire [8:6] high;
        assign high[6] = 0;
        for (i=6; i<8; i=i+1) begin : high_carry
            assign high[i+1] = g[i] | (p[i] & high[i]);
        end
        wire low = d[6];
        wire gh = high[8];
        wire ph = ~|(x[7:6] ^ B[7:6]);
        (* keep *) wire take = rem[6][7] | gh | (ph & low);
        assign q[5] = take;
        assign rem[5] = x ^ ({8{take}} & delta);
    end

    begin : stage4
        wire [7:0] x = {rem[5][6:0], A[4]};
        wire [7:0] g = x & bn, p = x | bn;
        wire [8:0] c, d;
        wire [7:0] delta;
        assign c[0] = 1'b1;
        assign d[0] = 0;
        genvar i;
        for (i=0; i<8; i=i+1) begin : bit_carry
            assign delta[i] = bn[i] ^ c[i];
            assign c[i+1] = delta[i] ? x[i] : bn[i];
            assign d[i+1] = (x[i] ^ B[i]) ? x[i] : d[i];
        end
        wire [8:6] high;
        assign high[6] = 0;
        for (i=6; i<8; i=i+1) begin : high_carry
            assign high[i+1] = g[i] | (p[i] & high[i]);
        end
        wire low = d[6];
        wire gh = high[8];
        wire ph = ~|(x[7:6] ^ B[7:6]);
        (* keep *) wire take = rem[5][7] | gh | (ph & low);
        assign q[4] = take;
        assign rem[4] = x ^ ({8{take}} & delta);
    end

    begin : stage3
        wire [7:0] x = {rem[4][6:0], A[3]};
        wire [7:0] g = x & bn, p = x | bn;
        wire [8:0] c, d;
        wire [7:0] delta;
        assign c[0] = 1'b1;
        assign d[0] = 0;
        genvar i;
        for (i=0; i<8; i=i+1) begin : bit_carry
            assign delta[i] = bn[i] ^ c[i];
            assign c[i+1] = delta[i] ? x[i] : bn[i];
            assign d[i+1] = (x[i] ^ B[i]) ? x[i] : d[i];
        end
        wire [8:6] high;
        assign high[6] = 0;
        for (i=6; i<8; i=i+1) begin : high_carry
            assign high[i+1] = g[i] | (p[i] & high[i]);
        end
        wire low = d[6];
        wire gh = high[8];
        wire ph = ~|(x[7:6] ^ B[7:6]);
        (* keep *) wire take = rem[4][7] | gh | (ph & low);
        assign q[3] = take;
        assign rem[3] = x ^ ({8{take}} & delta);
    end

    begin : stage2
        wire [7:0] x = {rem[3][6:0], A[2]};
        wire [7:0] g = x & bn, p = x | bn;
        wire [8:0] c, d;
        wire [7:0] delta;
        assign c[0] = 1'b1;
        assign d[0] = 0;
        genvar i;
        for (i=0; i<8; i=i+1) begin : bit_carry
            assign delta[i] = bn[i] ^ c[i];
            assign c[i+1] = delta[i] ? x[i] : bn[i];
            assign d[i+1] = (x[i] ^ B[i]) ? x[i] : d[i];
        end
        wire [8:6] high;
        assign high[6] = 0;
        for (i=6; i<8; i=i+1) begin : high_carry
            assign high[i+1] = g[i] | (p[i] & high[i]);
        end
        wire low = d[6];
        wire gh = high[8];
        wire ph = ~|(x[7:6] ^ B[7:6]);
        (* keep *) wire take = rem[3][7] | gh | (ph & low);
        assign q[2] = take;
        assign rem[2] = x ^ ({8{take}} & delta);
    end

    begin : stage1
        wire [7:0] x = {rem[2][6:0], A[1]};
        wire [7:0] g = x & bn, p = x | bn;
        wire [8:0] c, d;
        wire [7:0] delta;
        assign c[0] = 1'b1;
        assign d[0] = 0;
        genvar i;
        for (i=0; i<8; i=i+1) begin : bit_carry
            assign delta[i] = bn[i] ^ c[i];
            assign c[i+1] = delta[i] ? x[i] : bn[i];
            assign d[i+1] = (x[i] ^ B[i]) ? x[i] : d[i];
        end
        wire [8:6] high;
        assign high[6] = 0;
        for (i=6; i<8; i=i+1) begin : high_carry
            assign high[i+1] = g[i] | (p[i] & high[i]);
        end
        wire low = d[6];
        wire gh = high[8];
        wire ph = ~|(x[7:6] ^ B[7:6]);
        (* keep *) wire take = rem[2][7] | gh | (ph & low);
        assign q[1] = take;
        assign rem[1] = x ^ ({8{take}} & delta);
    end

    begin : stage0
        wire [7:0] x = {rem[1][6:0], A[0]};
        wire [7:0] g = x & bn, p = x | bn;
        wire [8:0] c, d;
        wire [7:0] delta;
        assign c[0] = 1'b1;
        assign d[0] = 0;
        genvar i;
        for (i=0; i<8; i=i+1) begin : bit_carry
            assign delta[i] = bn[i] ^ c[i];
            assign c[i+1] = delta[i] ? x[i] : bn[i];
            assign d[i+1] = (x[i] ^ B[i]) ? x[i] : d[i];
        end
        wire [8:6] high;
        assign high[6] = 0;
        for (i=6; i<8; i=i+1) begin : high_carry
            assign high[i+1] = g[i] | (p[i] & high[i]);
        end
        wire low = d[6];
        wire gh = high[8];
        wire ph = ~|(x[7:6] ^ B[7:6]);
        (* keep *) wire take = rem[1][7] | gh | (ph & low);
        assign q[0] = take;
        assign rem[0] = x ^ ({8{take}} & delta);
    end
    endgenerate
    assign result = (|B) ? {7'b0, q} : 16'b0;
    assign odd = (|B) ? {8'b0, rem[0]} : 16'b0;
endmodule
