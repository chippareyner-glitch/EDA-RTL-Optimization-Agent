"""Only mask the low bits before summing; generate the final carry independently."""

from masked import make
from itertools import product


def build(w, part, mask, phase, form):
    s = make(w, mask & 1, 0, 0, phase)
    k = lambda n: "(* keep *) " if n & mask else ""
    a = s.index("    wire co =")
    b = s.index("    always @", a)
    body = f"""    {k(2)}wire [{8 - w}:0] raw_high = data_out[7:{w}] + data_in[7:{w}];
    {k(4)}wire prop = &(data_out[7:{w}] ^ data_in[7:{w}]);
"""
    c = f"(more & raw_high[{8 - w}]) | (lo[{w}] & prop)"
    if part == 1:
        c = f"more & (raw_high[{8 - w}] | (lo[{w}] & prop))"
    if part == 2:
        c = f"(more & raw_high[{8 - w}]) | (lo[{w}] & (&(a[7:{w}] | b[7:{w}])))"
    top = ["prev[9] | (co & prev[8])", "prev[9] | (co & data_out[8])", "prev[9] ^ (co & data_out[8])"][
        form
    ]
    body += f"""    wire co = {c};
    wire [9:0] total = {{{top}, prev[8] ^ co, low}};
"""
    return s[:a] + body + s[b:]


def generate(i):
    assert i == 5
    for a in product([4, 5, 6, 7], range(3), [0, 1, 3, 7], [0, 1], [0, 1, 2]):
        yield "up-" + "".join(map(str, a)), build(*a)
