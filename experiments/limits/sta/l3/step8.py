"""Make the terminal count implicit in the low counter bits and share conditional toggles."""

from neg_chain import radix
from random import Random
from itertools import product

CASE = 8


def build(cut, mode, flag, form, counter, keep):
    v = radix(cut, mode, flag, 3, mode - 1)
    if counter:
        a = v.index("        if (rst) cnt")
        b = v.index("        res_valid <=", a)
        v = (
            v[:a]
            + [
                "",
                """        if (advance) cnt <= cnt + 1'b1;
        else cnt <= {3'b0, initiate};
""",
                """        cnt[3] <= ~rst & (&cnt[2:0]);
        cnt[2:1] <= rst ? 2'b00 : cnt[2:1] + cnt[0];
        cnt[0] <= initiate | (advance & ~cnt[0]);
""",
                """        if (rst) cnt <= 0;
        else if (|cnt[2:0]) cnt <= cnt + 1'b1;
        else cnt <= load;
""",
            ][counter]
            + v[b:]
        )
    if form:
        a = v.index("    genvar t;")
        b = v.index("    end\n", a)
        mid = """    wire [7:0] delta;
    genvar t;
    for (t=0;t<8;t=t+1) begin : arithmetic
        assign delta[t] = NEG_DIVISOR[t] ^ carry[t];
"""
        term = "delta[t] ? r[t] : NEG_DIVISOR[t]"
        if form == 2:
            term = f"t < {cut} ? (g[t] | (p[t] & carry[t])) : ({term})"
        if form == 3:
            term = f"t >= {cut} ? (g[t] | (p[t] & carry[t])) : ({term})"
        mid += "        assign carry[t+1] = " + term + ";\n"
        v = v[:a] + mid + v[b:]
        v = v.replace("(NEG_DIVISOR ^ carry[7:0])", "delta").replace(
            "r ^ NEG_DIVISOR ^ carry[7:0]", "r ^ delta"
        )
    if keep & 1:
        v = v.replace("    wire advance =", "    (* keep *) wire advance =")
    if keep & 2:
        v = v.replace("    wire hold =", "    (* keep *) wire hold =")
    return v


def generate():
    pool = list(product([3, 4, 5, 6], [1, 2], [0, 2, 3], range(4), [1, 2, 3], range(4)))
    for k in Random(78).sample(pool, 256):
        yield k, build(*k)
