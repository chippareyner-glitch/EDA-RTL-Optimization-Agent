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
        wire non_tie = s | m2 | m1;
        (* keep *) wire first = x[0] & advance;
        assign y[0] = advance ? (~x[0] & non_tie) : x[0];
        wire c1 = first;
        wire c2 = &{x[1:1],first};
        wire c3 = &{x[2:1],first};
        wire c4 = &{x[3:1],first};
        wire c5 = &{x[4:1],first};
        wire c6 = &{x[5:1],first};
        wire c7 = &{x[6:1],first};
        wire shared = &x[5:1];
        (* keep *) wire prop8 = shared & (&x[7:6]);
        wire c8 = first & prop8;
        wire c9 = &{x[8:8],c8};
        wire c10 = &{x[9:8],c8};
        wire c11 = &{x[10:8],c8};
        wire c12 = &{x[11:8],c8};
        wire c13 = &{x[12:8],c8};
        wire c14 = &{x[13:8],c8};
        (* keep *) wire prop15 = prop8 & (&x[14:8]);
        wire c15 = first & prop15;
        wire c16 = &{x[15:15],c15};
        (* keep *) wire c17 = &{x[16:15],c15};
        wire c18 = &{x[17:15],c15};
        (* keep *) wire c19 = &{x[18:15],c15};
        (* keep *) wire c20 = &{x[19:15],c15};
        wire c21 = &{x[20:15],c15};
        wire c22 = &{x[21:15],c15};
        wire c23 = &{x[22:15],c15};
        assign y[1] = x[1] ^ c1;
        assign y[2] = x[2] ^ c2;
        assign y[3] = x[3] ^ c3;
        assign y[4] = x[4] ^ c4;
        assign y[5] = x[5] ^ c5;
        assign y[6] = x[6] ^ c6;
        assign y[7] = x[7] ^ c7;
        assign y[8] = x[8] ^ c8;
        assign y[9] = x[9] ^ c9;
        assign y[10] = x[10] ^ c10;
        assign y[11] = x[11] ^ c11;
        assign y[12] = x[12] ^ c12;
        assign y[13] = (x[13] | c13) & ~c14;
        assign y[14] = (x[14] | c14) & ~c15;
        assign y[15] = (x[15] | c15) & ~c16;
        assign y[16] = x[16] ^ c16;
        assign y[17] = x[17] ^ c17;
        assign y[18] = x[18] ^ c18;
        assign y[19] = x[19] ^ c19;
        assign y[20] = x[20] ^ c20;
        assign y[21] = x[21] ^ c21;
        assign y[22] = x[22] ^ c22;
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
