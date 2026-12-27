"""Partition the conditional increment, exposing a small set of shared carry terms."""

from itertools import product
from modes import mode


def build(cut, ctrl, split, prop, sty):
    s = mode((cut, 24 - cut), ctrl, 0, 0)
    a = s.index("        wire g0")
    b = s.index("    end else begin", a)
    k = "(* keep *) "
    mid = ["        wire [23:0] k;", "        assign k[0] = up;"]
    if split:
        mid += ["        wire first = x[0] & up;", "        assign k[1] = first;"]
    for i in range(1 + split, 24):
        j = split if i <= cut else cut
        if i == cut:
            mid.append(f"        {k}wire skip = &x[{cut - 1}:{split}];")
            term = f"skip & k[{split}]"
        elif sty == 0:
            term = f"k[{i - 1}] & x[{i - 1}]"
        elif sty == 1:
            term = f"k[{j}] & (&x[{i - 1}:{j}])"
        else:
            term = f"&{{x[{i - 1}:{j}],k[{j}]}}"
        if i == cut and prop:
            mid.append("        (* keep *) wire high = " + term + ";")
            term = "high"
        mid.append(f"        assign k[{i}] = {term};")
    mid.append("        assign y = x ^ k;")
    return s[:a] + "\n".join(mid) + "\n" + s[b:]


def generate(i):
    assert i == 2
    for a in product([7, 8, 9, 10, 11, 12, 13, 14, 15], [0, 1, 5, 6], [0, 1], [0, 1], [0, 1, 2]):
        yield "rb-" + "-".join(map(str, a)), build(*a)
