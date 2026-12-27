"""Trade an independent lower comparison for a carry qualified by a mismatch."""

from itertools import product
from toggle import build as delta


def build(w, comp, upper, hold):
    v = delta(w, 0, 1, hold, 511)
    low = [
        "(x[i] ^ B[i]) ? x[i] : d[i]",
        "(x[i] ^ B[i]) ? bn[i] : d[i]",
        "(B[i] ? (x[i] & d[i]) : (x[i] | d[i]))",
        "i < 2 ? (c[i+1] & (|(x[i:0] ^ B[i:0]))) : ((x[i] ^ B[i]) ? x[i] : d[i])",
    ][comp]
    v = v.replace("(x[i] ^ B[i]) ? x[i] : d[i]", low)
    if upper & 1:
        v = v.replace("g[i] | (p[i] & high[i])", "(x[i] ^ B[i]) ? x[i] : high[i]")
    if upper & 2:
        v = v.replace(f"&p[7:{w}]", f"~|(x[7:{w}] ^ B[7:{w}])")
    return v


def generate(i):
    assert i == 4
    for a in product([2, 3, 4, 5, 6, 7], range(4), range(4), [0, 2]):
        yield "compare-" + "-".join(map(str, a)), build(*a)
