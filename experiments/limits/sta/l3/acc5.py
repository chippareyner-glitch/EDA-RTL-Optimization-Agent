"""Use raw addends to prepare carry groups in parallel with control decoding."""

from masked import make
from itertools import product
from random import Random

CASE = 5


def build(w, gate, form, pg, hold, style):
    s = make(4, 7, 1, 0, 0)
    left = s[: s.index("    (* keep *) wire [4:0] lo")]
    right = s[s.index("    wire [9:0] total") :]
    k = lambda n: "(* keep *) " if hold & n else ""
    op = "^" if pg else "|"
    mid = f"""    wire [7:0] raw = data_out[7:0];
    wire [7:0] p = raw {op} data_in;
    wire [7:0] g = raw & data_in;
    wire [7:0] low;
    wire [8:0] c;
    assign c[0] = 0;
"""
    if gate == 0:
        mid += f"""    {k(1)}wire [{w}:0] lo = a[{w-1}:0] + b[{w-1}:0];
    assign low[{w-1}:0] = lo[{w-1}:0];
    assign c[{w}] = lo[{w}];
"""
    else:
        mid += f"""    {k(1)}wire [{w}:0] lo = raw[{w-1}:0] + data_in[{w-1}:0];
    assign c[{w}] = more & lo[{w}];
"""
        if gate == 1:
            mid += f"    assign low[{w-1}:0] = a[{w-1}:0] + b[{w-1}:0];\n"
        else:
            mid += f"""    assign low[{w-1}:0] = more ? lo[{w-1}:0] : go ? data_in[{w-1}:0] : raw[{w-1}:0];
"""
    if form == 0:
        mid += f"    assign low[7:{w}] = a[7:{w}] + b[7:{w}] + c[{w}];\n"
    else:
        for j in range(w, 8):
            mid += f"    assign low[{j}] = a[{j}] ^ b[{j}] ^ c[{j}];\n"
            if j < 7:
                e = [
                    None,
                    f"(more & g[{j}]) | (p[{j}] & c[{j}])",
                    f"(a[{j}] & b[{j}]) | (p[{j}] & c[{j}])",
                    f"(a[{j}] ^ b[{j}]) ? c[{j}] : a[{j}]",
                ][form]
                mid += f"    assign c[{j+1}] = {e};\n"
    if style < 3:
        source = ["raw", "a", "raw"][style]
        second = ["data_in", "b", "data_in"][style]
        mid += f"""    {k(2)}wire [{8-w}:0] gen = {source}[7:{w}] + {second}[7:{w}];
    {k(4)}wire pass = &p[7:{w}];
"""
        co = [
            f"(more & gen[{8-w}]) | (pass & c[{w}])",
            f"gen[{8-w}] | (pass & c[{w}])",
            f"more & (gen[{8-w}] | (pass & c[{w}]))",
        ][style]
        mid += f"    wire co = {co};\n"
    else:
        mid += f"""    {k(2)}wire [8:0] raw_sum = raw + data_in;
    wire co = more & raw_sum[8];
"""
    return left + mid + right


def generate():
    pool = list(product([3, 4, 5, 6, 7], [0, 0, 1, 2], range(4), [0, 1], [0, 1, 3, 5, 7], range(4)))
    for k in Random(209).sample(pool, 400):
        yield k, build(*k)
