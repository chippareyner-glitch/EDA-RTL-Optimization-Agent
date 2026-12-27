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
        wire g0 = &x[10:0];
        wire c0 = up;
        assign y[0] = x[0] ^ (c0);
        assign y[1] = x[1] ^ (c0 & (&x[0:0]));
        assign y[2] = x[2] ^ (c0 & (&x[1:0]));
        assign y[3] = x[3] ^ (c0 & (&x[2:0]));
        assign y[4] = x[4] ^ (c0 & (&x[3:0]));
        assign y[5] = x[5] ^ (c0 & (&x[4:0]));
        assign y[6] = x[6] ^ (c0 & (&x[5:0]));
        assign y[7] = x[7] ^ (c0 & (&x[6:0]));
        assign y[8] = x[8] ^ (c0 & (&x[7:0]));
        assign y[9] = x[9] ^ (c0 & (&x[8:0]));
        assign y[10] = x[10] ^ (c0 & (&x[9:0]));
        wire g1 = &x[16:11];
        (* keep *) wire c1 = up & g0;
        assign y[11] = x[11] ^ (c1);
        assign y[12] = x[12] ^ (c1 & (&x[11:11]));
        assign y[13] = x[13] ^ (c1 & (&x[12:11]));
        assign y[14] = x[14] ^ (c1 & (&x[13:11]));
        assign y[15] = x[15] ^ (c1 & (&x[14:11]));
        assign y[16] = x[16] ^ (c1 & (&x[15:11]));
        (* keep *) wire c2 = up & g0 & g1;
        assign y[17] = x[17] ^ (c2);
        assign y[18] = x[18] ^ (c2 & (&x[17:17]));
        assign y[19] = x[19] ^ (c2 & (&x[18:17]));
        assign y[20] = x[20] ^ (c2 & (&x[19:17]));
        assign y[21] = x[21] ^ (c2 & (&x[20:17]));
        assign y[22] = x[22] ^ (c2 & (&x[21:17]));
        assign y[23] = x[23] ^ (c2 & (&x[22:17]));
    end else begin : other_width
        assign y = x + (illegal ? 1'bx : up);
    end
    // Match the all-X arithmetic result for modes 5 through 7.
    wire mode_mask = illegal ? 1'bx : 1'b0;
    assign abs_rounded_o = y ^ {DAT_WIDTH{mode_mask}};
    assign exact_zero_o = ~|{x, r, s};
    assign sign_o = (exact_zero_o & effective_subtraction_i) ? (rnd_mode_i == 3'b010) : sign_i;
endmodule
