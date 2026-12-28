"""Use OR or XOR half sums per range around the middle carry bypass."""

from random import Random
from prefix5 import build as prefix

CASE = 5


def build(carry, frm, prop, mask, cut, top, inv, order, form):
    s = prefix(2, 5, 6, carry, frm, prop, mask, inv, 0)
    if order:
        s = s.replace(
            "{8{more}} & data_out[7:0] & data_in",
            ["", "data_out[7:0] & data_in & {8{more}}", "data_in & {8{more}} & data_out[7:0]"][order],
        )
    if form:
        h = s.index("    wire [7:0] half_sum")
        j = s.index("    // A nonzero", h)
        terms = []
        for i in range(8):
            f = i >= cut if top else i < cut
            expr = [None, f"p[{i}] & ~g[{i}]", f"a[{i}] ^ b[{i}]"][form] if f else f"p[{i}] ^ g[{i}]"
            terms.append(f"    assign half_sum[{i}] = {expr};\n")
        s = s[:h] + "    wire [7:0] half_sum;\n" + "".join(terms) + s[j:]
    return s


def generate():
    r = Random(505)
    for _ in range(438):
        k = tuple(
            r.choice(q)
            for q in (
                [26, 26, 26, 30, 30, 62, 10, 18, 22, 58],
                [92, 92, 0, 66, 90, 88, r.randrange(128)],
                [1, 1, 1, 1, 5],
                [15, 15, 15, 14, 13, 11],
                range(1, 8),
                [0, 1],
                [0, 0, 0, 2],
                [0, 0, 0, 1, 2],
                [0, 1, 1, 2],
            )
        )
        yield k, build(*k)
    for carry in (26, 30):
        for frm in range(0, 256, 2):
            k = (carry, frm, 1, 15, 0, 0, 0, 0, 0)
            yield k, build(*k)
