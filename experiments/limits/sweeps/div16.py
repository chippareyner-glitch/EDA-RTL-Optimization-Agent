"""Unsigned restoring divider variant search. Strict greater-than, 8-bit wrapping."""

from explore import product, sweep


def stage(k, split, mode, keep, out):
    def a(i):
        return "(* keep *) " if keep & i else ""

    # g exports the carry with cin=0, p means the block passes cin (or generates already).
    k2 = split
    cg = ["g[i] | (p[i] & c[i])", "d[i+1] | (&p[i:0])", "g[i] | (p[i] & c[i])"][mode]
    d0 = "0"
    qo = f"gh | (ph & low)"
    if mode == 2:
        cg = f"(i < {k2}) ? (d[i+1] | (&p[i:0])) : (g[i] | (p[i] & c[i]))"
    get = ["x ^ ({8{take}} & (bn ^ c[7:0]))", "take ? (x ^ bn ^ c[7:0]) : x"][out]
    return f"""
    begin : stage{k}
        wire [7:0] x = {{rem[{k+1}][6:0], A[{k}]}};
        wire [7:0] g = x & bn, p = x | bn;
        wire [8:0] c, d;
        assign c[0] = 1'b1;
        assign d[0] = {d0};
        genvar i;
        for (i=0; i<8; i=i+1) begin : bit_carry
            assign c[i+1] = {cg};
            assign d[i+1] = g[i] | (p[i] & d[i]);
        end
        wire [8:{k2}] high;
        assign high[{k2}] = 0;
        for (i={k2}; i<8; i=i+1) begin : high_carry
            assign high[i+1] = g[i] | (p[i] & high[i]);
        end
        {a(1)}wire low = d[{k2}];
        {a(2)}wire gh = high[8];
        {a(2)}wire ph = &p[7:{k2}];
        {a(4)}wire take = rem[{k+1}][7] | {qo};
        assign q[{k}] = take;
        assign rem[{k}] = {get};
    end
"""


def div(cut, mode, keep, out, styles):
    header = """module div_16bit (
    input logic [15:0] A, input logic [7:0] B,
    output logic [15:0] result, output logic [15:0] odd
);
    wire [7:0] bn = ~B;
    wire [7:0] rem [0:9];
    wire [8:0] q;
    assign rem[9] = {1'b0,A[15:9]};
    generate
"""
    for k in reversed(range(9)):
        t = stage(k, cut, mode, keep, out)
        if not (styles >> k) & 1:
            t = stage(k, cut, 0, 4, out).replace("gh | (ph & low);", "d[8];")
        header += t
    return header + """    endgenerate
    assign result = (|B) ? {7'b0, q} : 16'b0;
    assign odd = (|B) ? {8'b0, rem[0]} : 16'b0;
endmodule
"""


if __name__ == "__main__":
    sweep(
        4,
        "div",
        [
            ("_".join(map(str, a)), div(*a))
            for a in product([3, 4, 5], [0, 2], [4, 6, 7], [0], [256, 257, 292, 341, 511])
        ],
    )
