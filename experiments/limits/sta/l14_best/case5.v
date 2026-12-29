module verified_accu(
    input clk, input rst_n, input [7:0] data_in, input valid_in,
    output wire valid_out, output wire [9:0] data_out
);
    // Stored as {active, at least two bytes, last byte or output pulse}.
    localparam [9:0] DATA_INV = 10'd256;
    localparam [2:0] STATE_INV = 3'd3;
    reg [9:0] stored;
    reg [2:0] phase;
    wire [2:0] state = phase ^ STATE_INV;
    assign data_out = stored ^ DATA_INV;
    wire more = state[2];
    wire pair_done = state[1];
    wire tail = state[0];
    assign valid_out = tail & ~more;
    wire go = more | ~tail | valid_in;
    wire retain = more | (tail & ~valid_in);
    wire next_more = go & ~(tail & more);
    wire [9:0] prev = data_out & {10{retain}};
    wire [7:0] a = prev[7:0], b = data_in & {8{go}};
    wire [7:0] ng = ~(data_out[7:0] & {8{more}} & data_in);
    wire [7:0] g = ~ng;
    (* keep *) wire [4:0] tap_g = {g[7], g[4], g[3], g[2], g[1]};
    (* keep *) wire [1:0] tap_ng = {ng[5], ng[0]};
    wire [7:0] np = ~(a | b);
    wire [7:0] p = ~np;
    wire [7:0] half_sum = p ^ g;
    // A nonzero carry implies that both raw operands are enabled.
    wire [7:0] raw_p = data_in | data_out[7:0];
    wire [7:0] c;
    assign c[0] = 0;
    assign c[1] = g[0];
    assign c[2] = (g[1] | (raw_p[1] & c[1]));
    assign c[3] = (g[2] | (raw_p[2] & c[2]));
    assign c[4] = (raw_p[3] & (g[3] | c[3]));
    (* keep *) wire gen5 = (raw_p[4] & (g[4] | (raw_p[3] & (g[3] | g[2]))));
    (* keep *) wire pass5 = &raw_p[4:2];
    assign c[5] = gen5 | (pass5 & c[2]);
    assign c[6] = (g[5] | (p[5] & c[5]));
    assign c[7] = (g[6] | (raw_p[6] & c[6]));
    (* keep *) wire gen8 = (p[7] & (g[7] | g[6]));
    (* keep *) wire pass8 = &p[7:6];
    wire co = gen8 | (pass8 & c[6]);
    wire [7:0] low = half_sum ^ c;
    wire [9:0] total = {prev[9] | (co & prev[8]), prev[8] ^ co, low};
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            phase <= STATE_INV;
            stored <= DATA_INV;
        end else begin
            phase <= STATE_INV ^ {next_more, more & ~tail, pair_done};
            stored <= total ^ DATA_INV;
        end
    end
endmodule
