"""Share the OR of the masked data and the raw carry-generation term."""

from random import Random
from phase5 import build as phase

CASE = 5


def build(cut, pg, mix, style, keep, frm, guard):
    s = phase(4, 16 if guard & 1 else 0, 1, 0, guard >> 1, 0, 0, 0)
    a = s.index("    wire [7:0] a =")
    b = s.index("    wire [9:0] total")
    k = lambda j: "(* keep *) " if j & keep else ""
    # When the two inputs can both be nonzero, the counter is nonzero.
    gen = [
        "data_in & data_out[7:0] & {8{more}}",
        "a & b",
        "data_out[7:0] & data_in & {8{go & retain}}",
    ][pg]
    prop = "a | b"
    code = """    wire [7:0] a = prev[7:0], b = data_in & {8{go}};
"""
    for i, (name, e) in enumerate([("g", gen), ("p", prop)]):
        if mix >> i & 1:
            code += f"    {k(1<<i)}wire [7:0] n{name} = ~({e});\n    wire [7:0] {name} = ~n{name};\n"
        else:
            code += f"    {k(1<<i)}wire [7:0] {name} = {e};\n"
    half = ["p & ~g", "a ^ b", "p ^ g"][style]
    code += f"""    wire [7:0] half_sum = {half};
    wire [7:0] c;
    assign c[0] = 0;
    genvar i;
    for (i=0; i<7; i=i+1) begin : chain
        assign c[i+1] = g[i] | (p[i] & c[i]);
    end
    wire [7:0] low = half_sum ^ c;
"""
    high = f"g[{cut}]"
    for i in range(cut + 1, 8):
        high = f"g[{i}] | (p[{i}] & ({high}))"
    pass_c = [f"&p[7:{cut}]", f"&half_sum[7:{cut}]", f"&(data_out[7:{cut}] | data_in[7:{cut}])"][frm]
    code += f"""    {k(4)}wire gen_hi = {high};
    {k(8)}wire pass_hi = {pass_c};
    wire co = gen_hi | (pass_hi & c[{cut}]);
"""
    return s[:a] + code + s[b:]


def generate():
    rng = Random(7489)
    for _ in range(575):
        k = tuple(
            rng.choice(p)
            for p in (
                [3, 4, 4, 5, 6],
                [0, 0, 1, 2],
                range(4),
                [0, 0, 1, 2],
                range(16),
                [0, 0, 1, 2],
                range(8),
            )
        )
        yield k, build(*k)
