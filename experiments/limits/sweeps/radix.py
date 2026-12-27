"""Radix-2 divider with explicit shift/hold control and bit-wise conditional negation."""

from explore import GOLD, sweep, product


def divider(cnt, form, keep, mode, inv, co):
    header = (GOLD / "case8/rtl.v").read_text().split("    reg [7:0] dividend_save")[0]

    def k(bit):
        return "(* keep *) " if keep & bit else ""

    if cnt == 0:
        reg = "reg start_cnt;"
        update = """        if (rst) start_cnt <= 0;
        else if (load) start_cnt <= 1;
        else if (last) start_cnt <= 0;"""
    else:
        reg = "wire start_cnt = |cnt;"
        update = ""
    loop = [
        "CO ? (r + NEG_DIVISOR) : r",
        "r ^ ({8{CO}} & (NEG_DIVISOR ^ carry[7:0]))",
        "CO ? (r ^ NEG_DIVISOR ^ carry[7:0]) : r",
    ][form]
    if mode == 0:
        step = """        if (rst) SR <= 0;
        else if (load) SR <= {7'b0,magnitude,1'b0};
        else if (last) SR <= {next_r, SR[7:1], CO};
        else if (start_cnt) SR <= {next_r[6:0], SR[7:1], CO, 1'b0};"""
    else:
        step = """        SR[0] <= (last & CO & ~rst) | (hold & SR[0]);
        SR[1] <= (initiate & magnitude[0]) | (advance & CO) | (hold_q & SR[1]);
        SR[7:2] <= ({6{initiate}} & magnitude[6:1]) |
                   ({6{advance}} & SR[6:1]) | ({6{hold_q}} & SR[7:2]);
        SR[8] <= (initiate & magnitude[7]) | (advance & SR[7]) |
                 (finish & next_r[0]) | (hold & SR[8]);
        SR[15:9] <= ({7{advance}} & next_r[6:0]) | ({7{finish}} & next_r[7:1]) |
                    ({7{hold}} & SR[15:9]);"""
    if mode == 2:
        step = step.split("        SR[8]")[0] + """        if (rst) SR[15:8] <= 0;
        else if (load) SR[15:8] <= {7'b0,magnitude[7]};
        else if (last) SR[15:8] <= next_r;
        else if (start_cnt) SR[15:8] <= {next_r[6:0], SR[7]};"""
    neg = ["value[i] ^ (enable & (|value[i-1:0]))", "value[i] ^ (|({8{enable}} & value[i-1:0]))"][inv]
    return (
        header
        + f"""    reg [15:0] SR;
    reg [7:0] NEG_DIVISOR;
    reg [3:0] cnt;
    {reg}
    reg neg_r, neg_q;
    wire last = cnt[3];
    wire load = ~start_cnt & opn_valid & ~res_valid;
    wire initiate = ~rst & load;
    wire finish = ~rst & last;
    wire advance = ~rst & start_cnt & ~last;
    wire hold = ~rst & ~load & ~start_cnt;
    wire hold_q = hold | finish;
    wire [7:0] r = SR[15:8];

    function automatic [7:0] conditional_neg;
        input [7:0] value;
        input enable;
        integer i;
        begin
            conditional_neg[0] = value[0];
"""
        + "".join(
            f"            conditional_neg[{i}] = "
            + neg.replace("[i]", f"[{i}]").replace("i-1", str(i - 1))
            + ";\n"
            for i in range(1, 8)
        )
        + f"""        end
    endfunction
    wire [7:0] magnitude = conditional_neg(dividend, sign & dividend[7]);
    assign result = {{conditional_neg(r, sign & neg_r), conditional_neg(SR[7:0], sign & neg_q)}};
    wire [7:0] g = r & NEG_DIVISOR;
    wire [7:0] p = r {'|' if co==0 else '^'} NEG_DIVISOR;
    wire [8:0] carry;
    assign carry[0] = 0;
    genvar t;
    for (t=0;t<8;t=t+1) begin : arithmetic
        assign carry[t+1] = g[t] | (p[t] & carry[t]);
    end
    {k(1)}wire gl = g[3] | (p[3] & carry[3]);
    {k(2)}wire gh = g[7] | (p[7] & (g[6] | (p[6] & (g[5] | (p[5] & g[4])))));
    {k(2)}wire ph = &p[7:4];
    {k(4)}wire CO = gh | (ph & gl);
    wire [7:0] next_r = {loop};
    always @(posedge clk) begin
        if (rst) cnt <= 0;
        else if (load) cnt <= 1;
        else if (last) cnt <= 0;
        else if (start_cnt) cnt <= cnt + 1'b1;
{update}
        res_valid <= rst ? 1'b0 : last ? 1'b1 : res_valid & ~res_ready;
        if (rst) begin
            neg_r <= 0;
            neg_q <= 0;
        end else if (load) begin
            neg_r <= dividend[7];
            neg_q <= dividend[7] ^ divisor[7];
        end
        if (initiate) NEG_DIVISOR <= conditional_neg(divisor, ~(sign & divisor[7]));
{step}
    end
endmodule
"""
    )


if __name__ == "__main__":
    sweep(
        8,
        "radix",
        [
            ("".join(map(str, a)), divider(*a))
            for a in product(range(2), [1, 2], [0, 2, 3, 7], range(3), range(2), range(2))
        ],
    )
