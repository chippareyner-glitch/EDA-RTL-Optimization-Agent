module verified_accu(
    input clk, input rst_n, input [7:0] data_in, input valid_in,
    output reg valid_out, output reg [9:0] data_out
);
    // Only phase zero may stall. In an active phase both operands pass.
    // A four-byte sum is at most 1020, so the top bit can rise only once.
    reg [1:0] state;
    wire [1:0] phase = state ^ 2'd1;
    (* keep *) wire more = |phase;
    wire go = ~valid_out | valid_in;
    wire retain = more | (valid_out & ~valid_in);
    wire [9:0] prev = data_out & {10{retain}};
    wire [7:0] a = prev[7:0], b = data_in & {8{go}};
    (* keep *) wire [7:0] ng = ~(data_in & data_out[7:0] & {8{more}});
    wire [7:0] g = ~ng;
    wire [7:0] np = ~(a | b);
    wire [7:0] p = ~np;
    wire [7:0] half_sum = p ^ g;
    wire [7:0] c;
    assign c[0] = 0;
    assign c[1] = g[0] | (p[0] & c[0]);
    assign c[2] = (g[1] | c[1]) & p[1];
    assign c[3] = (g[2] | c[2]) & p[2];
    assign c[4] = (g[3] | c[3]) & p[3];
    assign c[5] = (g[4] | c[4]) & p[4];
    assign c[6] = (g[5] | c[5]) & p[5];
    assign c[7] = (g[6] | c[6]) & p[6];
    wire [7:0] low = half_sum ^ c;
    (* keep *) wire gen_hi = g[7] | (p[7] & (g[6] | (p[6] & (g[5]))));
    (* keep *) wire pass_hi = &p[7:5];
    wire co = pass_hi ? (c[5] | gen_hi) : gen_hi;
    wire [9:0] total = {prev[9] | (co & data_out[8]), prev[8] ^ co, low};
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            state <= 2'd1;
            data_out <= 0;
            valid_out <= 0;
        end else begin
            state <= {phase[0], go & ~phase[1]} ^ 2'd1;
            valid_out <= phase == 2'b10;
            data_out <= total;
        end
    end
endmodule
