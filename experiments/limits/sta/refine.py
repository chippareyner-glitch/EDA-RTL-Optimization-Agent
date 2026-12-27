"""Explore the polarity of individual zero-padded rows and carry breakpoints."""

from shift_mix import mixed
from round_lsb import make
from itertools import product
import random


def barrel(params):
    order, gate, pol, row, high, rev = params
    ctrl = mixed(order, 0, 0, gate, 0)
    other = mixed(order, 7, 0, gate, 0)
    mux = mixed(order, 0, 1, gate, 0)
    v = ctrl.splitlines()
    for b in range(8):
        line = 15 - b
        if b == 4 and row:
            v[line] = mux.splitlines()[line]
        elif pol >> b & 1:
            v[line] = other.splitlines()[line]
    if high:
        v[8] = "    assign z[7] = in[7] & dec[0];"
        if high == 2:
            v[9] = "    assign z[6] = ~ctrl[1] & (ctrl[0] ? in[7] : in[6]);"
    if rev:
        v[8:16] = reversed(v[8:16])
    return "\n".join(v) + "\n"


def rounding(args):
    cut, ct, k, mask, alg = args
    s = make(cut, ct, 0, 1, k)
    if mask & 1:
        s = s.replace("assign exact_zero_o = ~|{x, r, s};", "assign exact_zero_o = (~|x) & ~(r | s);")
    if mask & 2:
        s = s.replace(
            "assign sign_o = (exact_zero_o & effective_subtraction_i) ? (rnd_mode_i == 3'b010) : sign_i;",
            """wire force_zero = exact_zero_o & effective_subtraction_i;
    assign sign_o = (force_zero & m1 & ~m0 & ~m2) | (~force_zero & sign_i);""",
        )
    if alg:
        s = s.replace("wire hi = first &", "wire hi = up &").replace(
            f"(&x[{cut - 1}:1]);", f"(&x[{cut - 1}:0]);"
        )
    return s


def generate(i):
    if i == 1:
        gen = random.Random(1347)
        for n in range(400):
            a = [
                gen.choice([(2, 1, 0, 3), (1, 2, 0, 3), (0, 1, 2, 3), (0, 2, 1, 3)]),
                gen.randrange(2),
                gen.randrange(16) * 16 + gen.choice([0, 0, 0, 15]),
                gen.randrange(2),
                gen.randrange(3),
                gen.randrange(2),
            ]
            yield f"tail-{n}", barrel(a)
    if i == 2:
        for a in product(
            [7, 8, 9, 10, 11, 12, 13], [0, 1, 3, 4, 5, 6, 7], [2, 3], [0, 1, 2, 3], [0, 1]
        ):
            yield "rz-" + "-".join(map(str, a)), rounding(a)
