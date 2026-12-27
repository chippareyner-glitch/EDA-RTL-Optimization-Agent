"""The per-bit change mask is also a select signal for the next carry."""

from div16 import div
from itertools import product


def build(w, cheap, control, hold, block):
    v = div(w, 0, 4, 0, block)
    v = v.replace(
        "        wire [8:0] c, d;",
        """        wire [8:0] c, d;
        wire [7:0] delta;""",
    )
    expr = "delta[i] ? x[i] : bn[i]"
    if cheap == 1:
        expr = "i < 4 ? (delta[i] ? x[i] : bn[i]) : (g[i] | (p[i] & c[i]))"
    if cheap == 2:
        expr = "i < 4 ? (g[i] | (p[i] & c[i])) : (delta[i] ? x[i] : bn[i])"
    v = v.replace("assign c[i+1] = g[i] | (p[i] & c[i]);", f"assign c[i+1] = {expr};")
    v = v.replace("(bn ^ c[7:0])", "delta")
    if control == 1:
        v = v.replace("g[i] | (p[i] & d[i])", "(x[i] ^ B[i]) ? x[i] : d[i]")
    elif control == 2:
        v = v.replace("g[i] | (p[i] & d[i])", "c[i+1] & (|(x[i:0] ^ B[i:0]))")
    if hold & 1:
        v = v.replace("wire [7:0] delta", "(* keep *) wire [7:0] delta")
    if hold & 2:
        v = v.replace("wire gh", "(* keep *) wire gh").replace("wire ph", "(* keep *) wire ph")
    return v.replace(
        "begin : bit_carry", "begin : bit_carry\n            assign delta[i] = bn[i] ^ c[i];"
    )


def generate(i):
    assert i == 4
    for a in product([3, 5], range(3), range(3), range(4), [257, 511]):
        yield "bitdelta-" + "-".join(map(str, a)), build(*a)
