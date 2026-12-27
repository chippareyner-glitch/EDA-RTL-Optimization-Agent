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
    reg [3:0] cnt;
    wire start_cnt = |cnt;
    reg neg_r, neg_q;
    wire last = cnt[3];
    wire load = ~start_cnt & opn_valid & ~res_valid;
    wire initiate = ~rst & load;
    wire finish = ~rst & last;
    wire advance = ~rst & start_cnt & ~last;
    wire hold = ~rst & ~load & ~start_cnt;
    wire hold_q = hold | finish;
    wire [7:0] r = SR[15:8];

    function automatic [7:0] conditional_neg;
        input [7:0] value;
        input enable;
        begin
            conditional_neg[0] = value[0];
            conditional_neg[1] = value[1] ^ (enable & (|value[0:0]));
            conditional_neg[2] = value[2] ^ (enable & (|value[1:0]));
            conditional_neg[3] = value[3] ^ (enable & (|value[2:0]));
            conditional_neg[4] = value[4] ^ (enable & (|value[3:0]));
            conditional_neg[5] = value[5] ^ (enable & (|value[4:0]));
            conditional_neg[6] = value[6] ^ (enable & (|value[5:0]));
            conditional_neg[7] = value[7] ^ (enable & (|value[6:0]));
        end
    endfunction
    wire [7:0] magnitude = conditional_neg(dividend, sign & dividend[7]);
    assign result = {conditional_neg(r, sign & neg_r), conditional_neg(SR[7:0], sign & neg_q)};
    wire [7:0] g = r & NEG_DIVISOR;
    wire [7:0] p = r | NEG_DIVISOR;
    wire [8:0] carry;
    assign carry[0] = 0;
    genvar t;
    for (t=0;t<8;t=t+1) begin : arithmetic
        assign carry[t+1] = g[t] | (p[t] & carry[t]);
    end
    (* keep *) wire gl = g[3] | (p[3] & carry[3]);
    (* keep *) wire gh = g[7] | (p[7] & (g[6] | (p[6] & (g[5] | (p[5] & g[4])))));
    (* keep *) wire ph = &p[7:4];
    wire CO = gh | (ph & gl);
    (* keep *) wire g45 = g[5] | (p[5] & g[4]);
    (* keep *) wire p45 = p[5] & p[4];
    wire c6 = g45 | (p45 & gl);
    wire c7 = g[6] | (p[6] & c6);
    wire [7:0] sub = r ^ NEG_DIVISOR ^ {c7, c6, carry[5:0]};
    wire shift_sub = advance & CO;
    wire shift_pass = advance & ~CO;
    wire last_sub = finish & CO;
    wire keep_r = hold | (finish & ~CO);
    always @(posedge clk) begin
        if (rst) cnt <= 0;
        else if (load) cnt <= 1;
        else if (last) cnt <= 0;
        else if (start_cnt) cnt <= cnt + 1'b1;

        res_valid <= rst ? 1'b0 : last ? 1'b1 : res_valid & ~res_ready;
        if (rst) begin
            neg_r <= 0;
            neg_q <= 0;
        end else if (load) begin
            neg_r <= dividend[7];
            neg_q <= dividend[7] ^ divisor[7];
        end
        if (initiate) NEG_DIVISOR <= conditional_neg(divisor, ~(sign & divisor[7]));
        SR[0] <= (last & CO & ~rst) | (hold & SR[0]);
        SR[1] <= (initiate & magnitude[0]) | shift_sub | (hold_q & SR[1]);
        SR[7:2] <= ({6{initiate}} & magnitude[6:1]) |
                   ({6{advance}} & SR[6:1]) | ({6{hold_q}} & SR[7:2]);
        SR[8] <= (initiate & magnitude[7]) | (advance & SR[7]) |
                 (last_sub & sub[0]) | (keep_r & SR[8]);
        SR[15:9] <= ({7{shift_sub}} & sub[6:0]) | ({7{shift_pass}} & r[6:0]) |
                    ({7{last_sub}} & sub[7:1]) | ({7{keep_r}} & r[7:1]);
    end
endmodule
