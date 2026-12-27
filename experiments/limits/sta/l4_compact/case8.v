`timescale 1ns/1ps
module verified_radix2_div(
    input wire clk,
    input wire rst,
    input wire [7:0] dividend,
    input wire [7:0] divisor,
    input wire sign,

    input wire opn_valid,
    output wire res_valid,
    input wire res_ready,
    output wire [15:0] result
);

    reg [15:0] SR;
    // A nonzero negated divisor always has its original ninth bit set.
    // Zero produces no carry even after dropping that bit.
    reg [7:0] NEG_DIVISOR;
    reg [3:0] state;
    reg neg_r, neg_q;
    // 0 is idle, 1..7 shift, 8 finishes, 9 waits for the consumer.
    wire shifting = |state[2:1] | (~state[3] & state[0]);
    wire last = state[3] & ~state[0];
    assign res_valid = state[3] & state[0];
    wire start_cnt = shifting | last;
    wire [3:0] cnt = {last, state[3] ? 3'b0 : state[2:0]};
    wire load = (~|state) & opn_valid;
    (* keep *) wire initiate = ~rst & load;
    wire finish = ~rst & last;
    (* keep *) wire advance = ~rst & shifting;
    wire hold = ~rst & (res_valid | ((~|state) & ~opn_valid));
    wire hold_q = hold | finish;
    wire [7:0] r = SR[15:8];

    function automatic [7:0] conditional_neg;
        input [7:0] value;
        input enable;
        begin
            conditional_neg[0] = value[0];
            conditional_neg[1] = value[1] ^ (|({1{enable}} & value[0:0]));
            conditional_neg[2] = value[2] ^ (|({2{enable}} & value[1:0]));
            conditional_neg[3] = value[3] ^ (|({3{enable}} & value[2:0]));
            conditional_neg[4] = value[4] ^ (|({4{enable}} & value[3:0]));
            conditional_neg[5] = value[5] ^ (|({5{enable}} & value[4:0]));
            conditional_neg[6] = value[6] ^ (|({6{enable}} & value[5:0]));
            conditional_neg[7] = value[7] ^ (|({7{enable}} & value[6:0]));
        end
    endfunction
    wire [7:0] magnitude = conditional_neg(dividend, sign & dividend[7]);
    assign result = {conditional_neg(r, sign & neg_r), conditional_neg(SR[7:0], sign & neg_q)};
    wire [7:0] g = r & NEG_DIVISOR;
    wire [7:0] p = r ^ NEG_DIVISOR;
    wire [8:0] carry;
    assign carry[0] = 0;
    genvar t;
    for (t=0;t<8;t=t+1) begin : arithmetic
        assign carry[t+1] = g[t] | (p[t] & carry[t]);
    end
    wire gl = carry[3];
    wire gh = g[7] | (p[7] & (g[6] | (p[6] & (g[5] | (p[5] & (g[4] | (p[4] & (g[3]))))))));
    wire ph = &p[7:3];
    wire CO = gh | (ph & gl);
    // When idle the unshifted remainder must be preserved.
    wire use_sub = start_cnt & CO;
    (* keep *) wire stay = hold | finish;
    wire [7:0] sub = r ^ (NEG_DIVISOR ^ carry[7:0]);
    wire [7:0] next_r = ({8{use_sub}} & sub) | ({8{hold | (start_cnt & ~CO)}} & r);
    wire [7:0] neg_d = conditional_neg(divisor, ~(sign & divisor[7]));
    wire top_d = (sign & divisor[7]) | (divisor[7] ^ (|divisor[6:0]));
    wire terminal = &state[2:0];
    wire waiting = last | (res_valid & ~res_ready);
    always @(posedge clk) begin
        state[3] <= ~rst & (terminal | waiting);
        state[2:1] <= (rst | state[3]) ? 2'b00 : state[2:1] + state[0];
        state[0] <= initiate | (advance & ~state[0]) | (~rst & waiting);
        if (rst) begin
            neg_r <= 0;
            neg_q <= 0;
        end else if (load) begin
            neg_r <= dividend[7];
            neg_q <= dividend[7] ^ divisor[7];
        end
        if (initiate) NEG_DIVISOR <= {top_d, neg_d[6:0]};
        SR[0] <= (last & CO & ~rst) | (hold & SR[0]);
        SR[1] <= (initiate & magnitude[0]) | (advance & CO) | (hold_q & SR[1]);
        SR[7:2] <= ({6{initiate}} & magnitude[6:1]) |
                   ({6{advance}} & SR[6:1]) | ({6{hold_q}} & SR[7:2]);
        SR[8] <= (initiate & magnitude[7]) | (advance & SR[7]) |
                 (stay & next_r[0]);
        SR[15:9] <= ({7{advance}} & next_r[6:0]) | ({7{stay}} & next_r[7:1]);
    end
endmodule
