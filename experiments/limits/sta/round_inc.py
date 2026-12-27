"""Place shared AND trees before the final XOR in a conditional increment."""

from modes import mode
from itertools import product


def make(w, ctrl, kind, keep):
    s = mode((9, 15), ctrl, 0, 0)
    a = s.index("        wire g0")
    b = s.index("    end else begin", a)
    mid = ["        wire [23:0] k;", "        assign k[0] = up;"]
    for i in range(1, 24):
        start = i - i % w if i % w else i - w
        if i % w:
            c = f"k[{i - 1}] & x[{i - 1}]"
            if kind & 1:
                c = f"&{{x[{i - 1}:{start}],k[{start}]}}"
        else:
            if kind & 2:
                start = 0
            c = f"k[{start}] & (&x[{i - 1}:{start}])"
        if keep & (1 if i % w == 0 else 2):
            mid.append(f"        (* keep *) wire c{i} = {c};")
            c = f"c{i}"
        mid.append(f"        assign k[{i}] = {c};")
    mid.append("        assign y = x ^ k;")
    return s[:a] + "\n".join(mid) + "\n" + s[b:]


def generate(i):
    assert i == 2
    for a in product([3, 4, 5, 6, 7, 8, 10, 11, 12], [0, 1, 5, 6], [0, 1, 2, 3], [1, 3]):
        yield "inc-" + "-".join(map(str, a)), make(*a)
