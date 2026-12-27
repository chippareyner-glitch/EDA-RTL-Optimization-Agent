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
    wire [7:0] g = a & b, p = a | b;
    wire [8:0] k;
    assign k[0] = 1'b0;
    genvar i;
    for (i=0; i<8; i=i+1) begin : bits
        assign k[i+1] = g[i] | (p[i] & k[i]);
    end
    wire [8:3] chain;
    assign chain[3] = 0;
    for (i=3; i<8; i=i+1) begin : upper
        assign chain[i+1] = g[i] | (p[i] & chain[i]);
    end
    wire group_g = chain[8];
    wire group_p = &p[7:3];
    wire co = group_g | (group_p & k[3]);
    wire [7:0] low = a ^ b ^ k[7:0];
    wire [9:0] total = {data_out[9] | (co & data_out[8]), data_out[8] ^ co, low};
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            phase <= 0;
            data_out <= 0;
            valid_out <= 0;
        end else begin
            phase <= {phase[0], go & ~phase[1]};
            valid_out <= phase == 2'b10;
            if (more) data_out <= total; else if (go) data_out <= data_in;
        end
    end
endmodule
