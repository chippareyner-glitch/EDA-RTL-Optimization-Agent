module verified_accu(
    input clk, input rst_n, input [7:0] data_in, input valid_in,
    output reg valid_out, output reg [9:0] data_out
);
    reg [1:0] phase;
    // Gray sequence 00, 01, 11, 10. A stall can occur only at 00.
    wire go = ~valid_out | valid_in;
    wire more = |phase;
    wire load = go & ~more;
    // Load masks the previous sum. On a stall the addend is zero.
    // Four unsigned bytes total at most 1020, so bit 9 cannot rise twice.
    wire [9:0] prev = data_out & {10{~load}};
    wire [7:0] a = prev[7:0], b = data_in & {8{go}};
    (* keep *) wire [4:0] lo = a[3:0] + b[3:0];
    wire [4:0] high = a[7:4] + b[7:4] + lo[4];
    wire [7:0] low = {high[3:0], lo[3:0]};
    (* keep *) wire [4:0] gen = a[7:4] + b[7:4];
    (* keep *) wire pass_c = &(a[7:4] | b[7:4]);
    wire co = gen[4] | (lo[4] & pass_c);
    wire [9:0] total = {prev[9] | (co & prev[8]), prev[8] ^ co, low};
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            phase <= 0;
            data_out <= 0;
            valid_out <= 0;
        end else begin
            phase <= {phase[0], go & ~phase[1]};
            valid_out <= phase == 2'b10;
            data_out <= total;
        end
    end
endmodule
