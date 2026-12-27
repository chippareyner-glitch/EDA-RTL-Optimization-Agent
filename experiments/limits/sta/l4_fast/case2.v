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
    wire advance = m1 ? ((r | s) & (m0 ^ sign_i)) : (~m0 & r);
    wire up = advance & (m2 | m1 | s | x[0]);
    wire [DAT_WIDTH-1:0] y;
    if (DAT_WIDTH == 24) begin : split
        assign y[0] = x[0] ^ up;
        wire first = x[0] & advance;
        wire c1 = first;
        wire c2 = &{x[1:1],first};
        wire c3 = &{x[2:1],first};
        wire c4 = &{x[3:1],first};
        wire c5 = &{x[4:1],first};
        wire c6 = &{x[5:1],first};
        (* keep *) wire c7 = first & (&x[6:1]);
        wire c8 = &{x[7:7],c7};
        wire c9 = &{x[8:7],c7};
        wire c10 = &{x[9:7],c7};
        wire c11 = &{x[10:7],c7};
        wire c12 = &{x[11:7],c7};
        wire c13 = &{x[12:7],c7};
        wire c14 = &{x[13:7],c7};
        wire c15 = &{x[14:7],c7};
        wire c16 = &{x[15:7],c7};
        (* keep *) wire c17 = first & (&x[16:1]);
        wire c18 = &{x[17:17],c17};
        wire c19 = &{x[18:17],c17};
        wire c20 = &{x[19:17],c17};
        wire c21 = &{x[20:17],c17};
        wire c22 = &{x[21:17],c17};
        wire c23 = &{x[22:17],c17};
        assign y[1] = (x[1] | c1) & ~c2;
        assign y[2] = (x[2] | c2) & ~c3;
        assign y[3] = (x[3] | c3) & ~c4;
        assign y[4] = (x[4] | c4) & ~c5;
        assign y[5] = (x[5] | c5) & ~c6;
        assign y[6] = x[6] ^ c6;
        assign y[7] = (x[7] | c7) & ~c8;
        assign y[8] = (x[8] | c8) & ~c9;
        assign y[9] = (x[9] | c9) & ~c10;
        assign y[10] = (x[10] | c10) & ~c11;
        assign y[11] = (x[11] | c11) & ~c12;
        assign y[12] = (x[12] | c12) & ~c13;
        assign y[13] = (x[13] | c13) & ~c14;
        assign y[14] = (x[14] | c14) & ~c15;
        assign y[15] = (x[15] | c15) & ~c16;
        assign y[16] = x[16] ^ c16;
        assign y[17] = (x[17] | c17) & ~c18;
        assign y[18] = (x[18] | c18) & ~c19;
        assign y[19] = (x[19] | c19) & ~c20;
        assign y[20] = (x[20] | c20) & ~c21;
        assign y[21] = (x[21] | c21) & ~c22;
        assign y[22] = (x[22] | c22) & ~c23;
        assign y[23] = x[23] ^ c23;
    end else begin : other_width
        assign y = x + (illegal ? 1'bx : up);
    end
    // Match the all-X arithmetic result for modes 5 through 7.
    wire mode_mask = illegal ? 1'bx : 1'b0;
    assign abs_rounded_o = y ^ {DAT_WIDTH{mode_mask}};
    assign exact_zero_o = ~|{x, r, s};
    assign sign_o = (exact_zero_o & effective_subtraction_i) ? (rnd_mode_i == 3'b010) : sign_i;
endmodule
