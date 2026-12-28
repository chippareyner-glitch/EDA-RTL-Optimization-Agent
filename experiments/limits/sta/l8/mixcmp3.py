"""Choose the comparator's equivalent data and select inputs along its two chains."""

from random import Random
from sign3 import build as sign

CASE = 3


def build(cut, low, high, gates, high_gates, test, mode, zero):
    s = sign(4, 3, cut, 1, 3, 0, mode, zero)
    start = s.index("        if (i==CUT)")
    end = s.index("    end\n    wire greater", start)
    # On the opposite-sign path p == x. At a differing bit, A == ~B.
    # The value at CUT is ignored when the high group is equal.
    s = s[:start] + f"""        localparam integer PICK = (i < CUT) ? {low} : {high};
        localparam integer MASK = (i < CUT) ? {gates} : {high_gates};
        wire decision = ((PICK >> (i%4)) & 1) ? A[i] : ~B[i];
        wire differ = ((MASK >> (i%4)) & 1) ? x[i] : p[i];
        if (i==CUT) assign gt[i+1] = decision;
        else assign gt[i+1] = differ ? decision : gt[i];
""" + s[end:]
    if test:
        s = s.replace("(|(p >> CUT))", "(|(x >> CUT))")
    return s


def generate():
    from itertools import product

    for lo, hi in product(range(16), repeat=2):
        k = (14, lo, hi, 0, 0, 0, 1, 1)
        yield k, build(*k)
    r = Random(823)
    for _ in range(403):
        k = tuple(
            r.choice(v)
            for v in (
                [13, 14, 14, 14, 15, 16, 17],
                [0, 0, 0, 15, r.randrange(16)],
                [0, 0, 15, r.randrange(16)],
                [0, 0, 0, 15, r.randrange(16)],
                [0, 0, 0, 15, r.randrange(16)],
                [0, 0, 1],
                [1, 1, 1, 2, 4],
                [0, 1, 1, 1, 2, 3],
            )
        )
        yield k, build(*k)
