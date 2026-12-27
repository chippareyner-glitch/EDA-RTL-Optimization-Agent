module verified_accu(
    input clk, input rst_n, input [7:0] data_in, input valid_in,
    output reg valid_out, output reg [9:0] data_out
);
    reg [1:0] phase;
    // Gray sequence 00, 01, 11, 10. A stall can occur only at 00.
    wire go = ~valid_out | valid_in;
    wire more = |phase;
    wire load = go & ~more;
    wire [7:0] a = data_out[7:0], b = data_in;
    (* keep *) wire [5:0] lo = a[4:0] + b[4:0];
    wire [3:0] hi = a[7:5] + b[7:5] + lo[5];
    wire [7:0] low = {hi[2:0],lo[4:0]};
    wire [3:0] u = a[7:5] + b[7:5];
    (* keep *) wire prop = &(a[7:5] ^ b[7:5]);
    wire co = u[3] | (lo[5] & prop);
    wire [9:0] total = {data_out[9] | (co & data_out[8]), data_out[8] ^ co, low};
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            phase <= 0;
            data_out <= 0;
            valid_out <= 0;
        end else begin
            phase <= {phase[0], go & ~phase[1]};
            valid_out <= phase == 2'b10;
            data_out <= (total & {10{more}}) | ({10{load}} & {2'b0,data_in}) | ({10{~go}} & data_out);
        end
    end
endmodule
