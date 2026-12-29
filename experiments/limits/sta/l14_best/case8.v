`timescale 1ns/1ps
module verified_radix2_div(
    input wire clk,
    input wire rst,
    input wire [7:0] dividend,
    input wire [7:0] divisor,
    input wire sign,

    input wire opn_valid,
    output reg res_valid,
    input wire res_ready,
    output wire [15:0] result
);

    reg [15:0] SR;
    // A nonzero negated divisor always has its original ninth bit set.
    // Zero produces no carry even after dropping that bit.
    reg [7:0] NEG_DIVISOR;
    // Shift through all eight codes. Zero also marks the idle phase.
    reg [2:0] phase;
    reg tag;
    wire moving = |phase;
    wire start_cnt = tag;
    wire feedback = phase[2] ? (phase[0] & ~phase[1]) : phase[1];
    // Logical iteration index for state comparison.
    reg [2:0] step;
    always @* begin
        case (phase)
            3'd0: step = 3'd0;
            3'd1: step = 3'd1;
            3'd2: step = 3'd2;
            3'd5: step = 3'd3;
            3'd3: step = 3'd4;
            3'd7: step = 3'd5;
            3'd6: step = 3'd6;
            3'd4: step = 3'd7;
            default: step = 3'bxxx;
        endcase
    end
    reg neg_r, neg_q;
    wire last = tag & ~moving;
    wire [3:0] cnt = {last,step};
    wire load = ~start_cnt & opn_valid & ~res_valid;
    (* keep *) wire initiate = ~rst & load;
    (* keep *) wire advance = ~rst & moving;
    wire next_busy = initiate | advance;
    wire [7:0] r = SR[15:8];

    function automatic [7:0] conditional_neg;
        input [7:0] value;
        input enable;
        begin
            conditional_neg[0] = value[0];
            conditional_neg[1] = value[1] ^ (|({1{enable}} & value[0:0]));
            conditional_neg[2] = value[2] ^ (|({2{enable}} & value[1:0]));
            conditional_neg[3] = value[3] ^ (|({3{enable}} & value[2:0]));
            conditional_neg[4] = value[4] ^ ((enable & (|value[2:0])) | (enable & (|value[3:3])));
            conditional_neg[5] = value[5] ^ ((enable & (|value[2:0])) | (enable & (|value[4:3])));
            conditional_neg[6] = value[6] ^ ((enable & (|value[2:0])) | (enable & (|value[5:3])));
            conditional_neg[7] = value[7] ^ ((enable & (|value[2:0])) | (enable & (|value[6:3])));
        end
    endfunction
    wire [7:0] abs_in = conditional_neg(dividend, sign & dividend[7]);
    wire [7:0] magnitude = {dividend[7] & (~sign | ~|dividend[6:0]), abs_in[6:0]};
    assign result = {conditional_neg(r, sign & neg_r), conditional_neg(SR[7:0], sign & neg_q)};
    wire [7:0] g = r & NEG_DIVISOR;
    wire [7:0] p = r | NEG_DIVISOR;
    wire [8:0] carry;
    assign carry[0] = 0;
    wire [7:0] delta;
    wire gl = carry[2];
    (* keep *) wire mid_g = (g[4] | (p[4] & (g[3] | (p[3] & g[2]))));
    wire top_g = (p[7] & (g[7] | (p[6] & (g[6] | g[5]))));
    wire kill0 = ~(p[5] & p[6] & p[7]);
    (* keep *) wire kill1 = ~(p[2] & p[3] & p[4]);
    wire gh = top_g | (~kill0 & mid_g);
    wire ph = ~(kill0 | kill1);
    genvar t;
    for (t=0;t<8;t=t+1) begin : arithmetic
        assign delta[t] = NEG_DIVISOR[t] ^ carry[t];
        if (t == 4) begin : shortcut
            assign carry[t+1] = (~kill1 | mid_g) & (mid_g | gl);
        end else begin : single_bit
            localparam [7:0] MAJORITY = 8'd7;
            assign carry[t+1] = MAJORITY[t] ? (g[t] | (p[t] & carry[t])) :
                                (delta[t] ? r[t] : NEG_DIVISOR[t]);
        end
    end
    // CO is also safe during backpressure. The held remainder is
    // already below the divisor, or the divisor is zero.
    wire CO = gh | (ph & gl);
    (* keep *) wire stay = ~(rst | initiate | moving);
    wire finish = ~rst & last;
    // r < 2*D for a nonzero divisor. On a successful subtraction
    // r-D is at most min(D-1,255-D) <= 127. D=0 never carries.
    wire [6:0] sub = r[6:0] ^ delta[6:0];
    // If CO=1 and gh=0, ph & gl are both one. Each high pair
    // propagates without generating. The high difference then vanishes.
    wire [5:0] next_r;
    assign next_r[0] = r[0] ^ (CO & delta[0]);
    assign next_r[1] = (CO & sub[1]) | (~CO & r[1]);
    assign next_r[2] = (gh & sub[2]) | (~CO & r[2]);
    assign next_r[3] = (CO & sub[3]) | (~CO & r[3]);
    assign next_r[4] = (gh & sub[4]) | (~CO & r[4]);
    assign next_r[5] = r[5] ^ (CO & delta[5]);
    wire before7 = (advance & r[6]) | (stay & r[7]);
    wire after7 = (advance & sub[6]);
    wire shift_one = advance & CO;
    wire shift_zero = advance & ~CO;
    wire tail_one = stay & CO;
    wire tail_zero = stay & ~CO;
    always @(posedge clk) begin
        tag <= next_busy;
        phase[2:1] <= phase[1:0] & {2{~rst}};
        phase[0] <= initiate | (~rst & feedback);
        res_valid <= finish | (~rst & res_valid & ~res_ready);
        if (rst) begin
            neg_r <= 0;
            neg_q <= 0;
        end else if (load) begin
            neg_r <= dividend[7];
            neg_q <= dividend[7] ^ divisor[7];
        end
        if (initiate) NEG_DIVISOR <= conditional_neg(divisor, ~(sign & divisor[7]));
        // Loading and all seven shifts clear bit zero before the last step.
        // During a stall the remainder is already reduced and CO is zero.
        SR[0] <= tail_one | (tail_zero & SR[0]);
        SR[1] <= (initiate & magnitude[0]) | shift_one | (stay & SR[1]);
        SR[7:2] <= ({6{initiate}} & magnitude[6:1]) |
                   ({6{advance}} & SR[6:1]) | ({6{stay}} & SR[7:2]);
        SR[8] <= (initiate & magnitude[7]) | (advance & SR[7]) |
                 (stay & next_r[0]);
        SR[9] <= (advance & next_r[0]) | (stay & next_r[1]);
        SR[10] <= (advance & next_r[1]) | (stay & next_r[2]);
        SR[11] <= ((gh & (advance & sub[2])) | (shift_zero & r[2])) | (stay & next_r[3]);
        SR[12] <= (advance & next_r[3]) | (stay & next_r[4]);
        SR[13] <= (advance & next_r[4]) | (stay & next_r[5]);
        SR[14] <= (advance & next_r[5]) | ((stay & gh & sub[6]) | (tail_zero & r[6]));
        SR[15] <= (before7 & ~CO) | (after7 & gh);
    end
endmodule
