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
    wire advance = (m1 & ((m0 & ~sign_i) | (~m0 & sign_i)) & (r | s)) | (~m1 & ~m0 & r);
    wire up = advance & (m2 | m1 | s | x[0]);
    wire [DAT_WIDTH-1:0] y;
    if (DAT_WIDTH == 24) begin : split
        assign y[0] = x[0] ^ up;
        wire first = x[0] & advance;
        wire c1 = first;
        wire c2 = &{x[1:1],first};
        (* keep *) wire c3 = first & (&x[2:1]);
        wire c4 = &{x[3:3],c3};
        wire c5 = &{x[4:3],c3};
        wire c6 = &{x[5:3],c3};
        wire c7 = &{x[6:3],c3};
        wire c8 = &{x[7:3],c3};
        wire c9 = &{x[8:3],c3};
        wire c10 = &{x[9:3],c3};
        wire c11 = &{x[10:3],c3};
        wire c12 = &{x[11:3],c3};
        wire c13 = &{x[12:3],c3};
        wire c14 = &{x[13:3],c3};
        (* keep *) wire c15 = first & (&x[14:1]);
        wire c16 = &{x[15:15],c15};
        wire c17 = &{x[16:15],c15};
        wire c18 = &{x[17:15],c15};
        wire c19 = &{x[18:15],c15};
        wire c20 = &{x[19:15],c15};
        wire c21 = &{x[20:15],c15};
        wire c22 = &{x[21:15],c15};
        wire c23 = &{x[22:15],c15};
        assign y[1] = (x[1] | c1) & ~c2;
        assign y[2] = x[2] ^ c2;
        assign y[3] = (x[3] | c3) & ~c4;
        assign y[4] = (x[4] | c4) & ~c5;
        assign y[5] = (x[5] | c5) & ~c6;
        assign y[6] = (x[6] | c6) & ~c7;
        assign y[7] = (x[7] | c7) & ~c8;
        assign y[8] = (x[8] | c8) & ~c9;
        assign y[9] = (x[9] | c9) & ~c10;
        assign y[10] = (x[10] | c10) & ~c11;
        assign y[11] = (x[11] | c11) & ~c12;
        assign y[12] = (x[12] | c12) & ~c13;
        assign y[13] = (x[13] | c13) & ~c14;
        assign y[14] = x[14] ^ c14;
        assign y[15] = (x[15] | c15) & ~c16;
        assign y[16] = (x[16] | c16) & ~c17;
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
