"""Split carry propagation across the four available clocks."""

from explore import GOLD, sweep, product
from pathlib import Path


def pipe(sizes, w, style, keep, phase, invert):
    # The reference uses literal slice boundaries at 16, 32 and 48.
    # Preserve that behaviour for non-standard parameters.
    ref = (GOLD / "case7/rtl.v").read_text()
    header, tail = ref.split("reg stage1;", 1)
    body = "reg stage1;" + tail.split("endmodule")[0]
    v = header + """generate
    if (DATA_WIDTH == 64 && STG_WIDTH == 16) begin : pipeline
        reg [2:0] valid;
        reg [64:0] result_q;
        wire [64:0] final_sum;
        always @(posedge clk or negedge rst_n) begin
            if (!rst_n) begin
                valid <= 0;
                o_en <= 0;
                result_q <= 0;
            end else begin
                valid <= {valid[1:0], i_en};
                o_en <= valid[2];
                if (valid[2]) result_q <= final_sum;
            end
        end
        assign result = result_q;
"""
    lo = 0
    for j, n in enumerate(sizes):
        hi = lo + n - 1
        a = "(* keep *) " if keep & 1 else ""
        b = "(* keep *) " if keep & 2 else ""
        m = (n + w - 1) // w
        v += f"""
        begin : chunk{j}
            wire [{n-1}:0] x = adda[{hi}:{lo}], y = addb[{hi}:{lo}];
            wire [{n}:0] sum;
"""
        if style == 0:
            v += "            assign sum = x + y;\n"
        else:
            v += f"""            wire [{n-1}:0] g = x & y, p = x {'|' if style==1 else '^'} y;
            wire [{n}:0] carry;
            assign carry[0] = 0;
            genvar i;
            for (i=0;i<{n};i=i+1) begin : bit_adder
                if (i % {w} == {w-1} && i >= {w}) begin : group
                    localparam L = i+1-{w};
                    wire [{w}:0] c;
                    assign c[0] = 0;
                    genvar t;
                    for (t=0;t<{w};t=t+1) begin : prefix
                        assign c[t+1] = g[L+t] | (p[L+t] & c[t]);
                    end
                    {a}wire gg = c[{w}];
                    {b}wire pg = &p[i:L];
                    assign carry[i+1] = gg | (pg & carry[L]);
                end else begin : simple
                    assign carry[i+1] = g[i] | (p[i] & carry[i]);
                end
            end
            assign sum = {{carry[{n}], (x ^ y ^ carry[{n-1}:0])}};
"""
        inv = "~" if invert else ""
        v += f"""            reg [{n}:0] r1, r2, r3;
            always @(posedge clk) begin
                r1 <= {inv}sum;
"""
        for stage in (2, 3):
            prev = f"r{stage-1}"
            if j and stage == 2 + int(len(sizes) == 3 and j == 2 or phase == 1 and len(sizes) == 2):
                plus = f"{inv}chunk{j-1}.r{stage-1}[{sizes[j-1]}]"
                s = f"{inv}({inv}{prev} + ({plus}))"
            else:
                s = prev
            v += f"                r{stage} <= {s};\n"
        c = 1 if hi == 63 else 0
        v += f"""            end
            assign final_sum[{hi+c}:{lo}] = {inv}r3[{n-1+c}:0];
        end
"""
        lo += n
    return v + "    end else begin : original_widths\n" + body + "    end\nendgenerate\nendmodule\n"


if __name__ == "__main__":
    groups = [
        (32, 32),
        (24, 20, 20),
        (22, 22, 20),
        (20, 20, 24),
        (24, 24, 16),
        (16, 24, 24),
        (28, 18, 18),
    ]
    choices = [(s, 4, 0, 0, 0, 0) for s in groups] + [
        (s, w, t, k, 0, 0) for s, w, t, k in product(groups, [3, 4, 5, 6], [1, 2], [0, 1, 2, 3])
    ]
    sweep(7, "pipe", [("_".join(map(str, a[0] + a[1:])), pipe(*a)) for a in choices])
