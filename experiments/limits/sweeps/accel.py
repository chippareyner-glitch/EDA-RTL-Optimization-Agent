"""Control and carry variants for the 4-sample accumulator."""

from explore import sweep, product


def make(w, keep, form, control, sat):
    high = ["data_out[9] ^ (co & data_out[8])", "data_out[9] | (co & data_out[8])"][sat]
    a = "(* keep *) " if keep & 1 else ""
    b = "(* keep *) " if keep & 2 else ""
    c = "(* keep *) " if keep & 4 else ""
    update = [
        "if (go) phase <= {phase[0],~phase[1]};",
        "phase <= {phase[0], go & ~phase[1]};",
        "phase <= {phase[0], ~phase[1] & (valid_in | ~valid_out)};",
    ][control]
    body = [
        "if (more) data_out <= total; else if (go) data_out <= data_in;",
        "data_out <= (total & {10{more}}) | ({10{load}} & {2'b0,data_in}) | ({10{~go}} & data_out);",
        "if (go) data_out <= more ? total : data_in;",
        "data_out <= more ? total : (go ? data_in : data_out);",
    ][form]
    return f"""module verified_accu(
    input clk, input rst_n, input [7:0] data_in, input valid_in,
    output reg valid_out, output reg [9:0] data_out
);
    reg [1:0] phase;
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
    wire [8:{w}] chain;
    assign chain[{w}] = 0;
    for (i={w}; i<8; i=i+1) begin : upper
        assign chain[i+1] = g[i] | (p[i] & chain[i]);
    end
    {a}wire group_g = chain[8];
    {b}wire group_p = &p[7:{w}];
    {c}wire co = group_g | (group_p & k[{w}]);
    wire [7:0] low = a ^ b ^ k[7:0];
    wire [9:0] total = {{{high}, data_out[8] ^ co, low}};
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            phase <= 0;
            data_out <= 0;
            valid_out <= 0;
        end else begin
            {update}
            valid_out <= phase == 2'b10;
            {body}
        end
    end
endmodule
"""


if __name__ == "__main__":
    sweep(
        5,
        "accel",
        [
            ("".join(map(str, a)), make(*a))
            for a in product([3, 4, 5], [0, 1, 2, 3, 7], [0, 1, 2], [0, 1], [0, 1])
        ],
    )
