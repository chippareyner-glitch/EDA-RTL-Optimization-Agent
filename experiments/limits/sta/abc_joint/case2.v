module fp_rounding #(
    parameter DAT_WIDTH = 24
) (
    input wire [DAT_WIDTH-1:0]  abs_value_i,
    input wire                  sign_i,
    input wire [1:0]            round_sticky_bits_i,
    input wire [2:0]            rnd_mode_i,
    input wire                  effective_subtraction_i,
    output wire [DAT_WIDTH-1:0] abs_rounded_o,
    output wire                 sign_o,
    output wire                 exact_zero_o
);

    wire [DAT_WIDTH-1:0] x = abs_value_i;
    wire r = round_sticky_bits_i[1], s = round_sticky_bits_i[0];
    wire m0 = rnd_mode_i[0], m1 = rnd_mode_i[1], m2 = rnd_mode_i[2];
    wire illegal = m2 & (m1 | m0);
    wire up = m1 ? ((r | s) & (m0 ^ sign_i)) : (r & (m2 | (~m0 & (s | x[0]))));
    wire [DAT_WIDTH-1:0] y;
    if (DAT_WIDTH == 24) begin : split
        assign y[9:0] = x[9:0] + up;
        (* keep *) wire p1 = &x[9:0];
        wire c1 = up & p1;
        assign y[16:10] = x[16:10] + c1;
        wire p2 = &x[16:0];
        wire c2 = up & p2;
        assign y[23:17] = x[23:17] + c2;
    end else begin : other_width
        assign y = x + (illegal ? 1'bx : up);
    end
    // Match the all-X arithmetic result for modes 5 through 7.
    wire mode_mask = illegal ? 1'bx : 1'b0;
    assign abs_rounded_o = y ^ {DAT_WIDTH{mode_mask}};
    assign exact_zero_o = ~|{x, r, s};
    assign sign_o = (exact_zero_o & effective_subtraction_i) ? (rnd_mode_i == 3'b010) : sign_i;
endmodule
