module verified_accu(
    input clk, input rst_n, input [7:0] data_in, input valid_in,
    output reg valid_out, output reg [9:0] data_out
);
    reg [1:0] count;
    // Gray sequence 00, 01, 11, 10. A stall can occur only at 00.
    wire go = ~valid_out | valid_in;
    wire more = |count;
    wire load = go & ~more;
    wire [9:0] a = data_out;
    wire [7:0] b = data_in;
    wire [3:0] lo = a[2:0] + b[2:0];
    wire [6:0] hi = a[9:3] + b[7:3] + lo[3];
    wire [9:0] total = {hi,lo[2:0]};
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            count <= 0;
            data_out <= 0;
            valid_out <= 0;
        end else begin
            if (go | more) count <= {count[0], ~count[1]};
            valid_out <= count == 2'b10;
            data_out <= (total & {10{more}}) | ({10{load}} & {2'b0,data_in}) | ({10{~go}} & data_out);
        end
    end
endmodule
