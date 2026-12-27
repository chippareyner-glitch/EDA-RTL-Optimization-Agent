"""Keep complementary endpoints in the same minterm group while sharing the upper pair."""

from split_shift import build as shifter
from random import Random
from itertools import product

CASE = 1


def build(first, upper, low, top, hold, shuffle):
    terms = [(1, 2, 0, 3), (0, 2, 1, 3), (2, 1, 0, 3), (1, 2, 3, 0)][first]
    s = shifter((1, 0, 2), 0, terms, 2, 7, 0, 48, 0)
    a = s.index("    assign z[4]")
    b = s.index("    assign out[0]")
    old = s[a:b].splitlines()
    attr = "(* keep *) " if hold & 1 else ""
    middle = "ctrl[1] ? in[7] : in[5]"
    shared = "pair" if hold & 1 else "(" + middle + ")"
    opts = [
        f"ctrl[0] ? {shared} : (ctrl[1] ? in[6] : in[4])",
        f"(ctrl[0] & {shared}) | (dec[0] & in[4]) | (dec[1] & in[6])",
        f"(dec[0] & in[4]) | (dec[1] & in[6]) | (ctrl[0] & {shared})",
        f"(ctrl[0] & {shared}) | (~ctrl[0] & (ctrl[1] ? in[6] : in[4]))",
    ]
    z5 = [
        f"ctrl[0] ? (ctrl[1] ? 1'b0 : in[6]) : {shared}",
        f"(dec[2] & in[6]) | (~ctrl[0] & {shared})",
        f"(~ctrl[0] & {shared}) | (dec[2] & in[6])",
    ]
    v = f"    {attr}wire pair = {middle};\n" if hold & 1 else ""
    v += f"    assign z[4] = {opts[upper]};\n    assign z[5] = {z5[low]};\n"
    v += old[2] + "\n"
    v += [
        old[3],
        "    assign z[7] = dec[0] & in[7];",
        "    assign z[7] = ~ctrl[1] & ~ctrl[0] & in[7];",
    ][top] + "\n"
    out = s[b : -len("endmodule\n")].splitlines()
    if shuffle == 1:
        out = out[4:] + out[:4]
    if shuffle == 2:
        out.reverse()
    v = s[:a] + v + "\n".join(out) + "\nendmodule\n"
    if hold & 2:
        v = v.replace("wire [3:0] dec;", "(* keep *) wire [3:0] dec;")
    return v


def generate():
    pool = list(product(range(4), range(4), range(3), [0, 0, 0, 1, 2], [0, 0, 1, 2, 3], range(3)))
    for k in Random(81).sample(pool, 260):
        yield k, build(*k)
