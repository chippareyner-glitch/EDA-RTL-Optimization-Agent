module verified_accu(
    input clk, input rst_n, input [7:0] data_in, input valid_in,
    output reg valid_out, output reg [9:0] data_out
);
    reg [1:0] phase;
    wire go = ~valid_out | valid_in;
    wire more = |phase;
    wire load = go & ~more;
    wire [7:0] a = data_out[7:0], b = data_in;
    wire [3:0] lo = a[2:0] + b[2:0];
    wire [5:0] hi = a[7:3] + b[7:3] + lo[3];
    wire [7:0] low = {hi[4:0],lo[2:0]};
    wire co = hi[5];
    wire [9:0] total = {data_out[9] ^ (co & data_out[8]), data_out[8] ^ co, low};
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
