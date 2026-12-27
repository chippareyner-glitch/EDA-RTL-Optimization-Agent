"""Share strict comparison and incremented subtraction across sliced carry groups."""

from div16 import div
from itertools import product


def make(cut, method, gate, hold, mask):
    s = div(cut, 0, hold, 0, mask)
    if method == 1:
        s = s.replace("p = x | bn;", "p = x ^ bn;")
    if method in (2, 3):
        s = s.replace("assign d[0] = 0;", "assign d[0] = 1'b1;")

        def fix(line):
            if "wire take =" in line:
                a, b = line.split(" | ", 1)
                return (
                    a
                    + " | ((|("
                    + ("x ^ B" if method == 2 else "x ^ bn ^ c[7:0]")
                    + ")) & ("
                    + b[:-1]
                    + "));"
                )
            return line

        s = "\n".join(map(fix, s.splitlines())) + "\n"
    if method in (4, 5):
        s = s.replace(
            "assign d[i+1] = g[i] | (p[i] & d[i]);", """assign d[i+1] = (x[i] ^ B[i]) ? x[i] : d[i];"""
        )
        if method == 5:
            s = s.replace(
                "assign c[i+1] = g[i] | (p[i] & c[i]);", "assign c[i+1] = d[i+1] | (&p[i:0]);"
            )
    if method in (6, 7):
        s = s.replace("assign c[i+1] = g[i] | (p[i] & c[i]);", "assign c[i+1] = d[i+1] | (&p[i:0]);")
        if method == 7:
            s = s.replace("p = x | bn;", "p = x ^ bn;")
    if gate == 1:
        s = s.replace("x ^ ({8{take}} & (bn ^ c[7:0]))", "take ? (x ^ bn ^ c[7:0]) : x")
    if gate == 2:
        s = s.replace("x ^ ({8{take}} & (bn ^ c[7:0]))", "x ^ ({8{take}} & (B ^ ~c[7:0]))")
    return s


def generate(i):
    assert i == 4
    for a in product([3, 4, 5], range(8), [0, 1], [4, 6], [257, 511]):
        yield "cmp-" + "-".join(map(str, a)), make(*a)
