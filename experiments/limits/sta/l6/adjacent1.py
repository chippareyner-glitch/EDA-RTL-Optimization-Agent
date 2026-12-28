"""Use a shared adjacent pair or low decoder for the last three upper output bits."""

from random import Random
from product1 import build as product

CASE = 1


def build(order, form, neg, mask, keep, style, term, merge):
    s = product(order, 4, neg, mask, 0, 0, form, 0, 0)
    pair = [
        "ctrl[0] ? in[7] : in[6]",
        "(ctrl[0] & in[7]) | (~ctrl[0] & in[6])",
        "(ctrl[0] | in[6]) & (~ctrl[0] | in[7])",
    ][style]
    idx = s.index("    wire z0 =")
    k = lambda i: "(* keep *) " if keep >> i & 1 else ""
    s = s[:idx] + f"    {k(0)}wire upper = {pair};\n" + s[idx:]
    for i in (1, 2, 3):
        if term >> (i - 1) & 1:
            a = s.index(f"    wire z{i} =")
            b = s.index(";", a)
            f = [
                "",
                "(~ctrl[0] & pair) | (~ctrl[1] & ctrl[0] & in[6])",
                "~ctrl[1] & upper",
                "d0 & in[7]",
            ][i]
            s = s[:a] + f"    {k(i)}wire z{i} = ~({f})" + s[b:]
    if merge:
        z0 = [
            "",
            "(n0 | in[4]) & (n1 | in[5]) & (~ctrl[1] | upper)",
            "(d0 & in[4]) | (d1 & in[5]) | (ctrl[1] & upper)",
            "(d0 & in[4]) | (d2 & in[6]) | (ctrl[0] & pair)",
        ][merge]
        a = s.index("    wire z0 =")
        b = s.index(";", a)
        s = s[:a] + f"    {k(4)}wire z0 = ~({z0})" + s[b:]
    return s


def generate():
    r = Random(176)
    for _ in range(414):
        k = tuple(
            r.choice(q)
            for q in (
                [(1, 2, 3, 0), (2, 1, 3, 0), (1, 2, 0, 3)],
                [0, 1, 1, 2],
                [1, 3, 3, 5, 7],
                [32, 96, 96, 96, 112],
                range(32),
                range(3),
                [1, 2, 2, 3, 6, 7],
                [0, 0, 0, 1, 2, 3],
            )
        )
        yield k, build(*k)
