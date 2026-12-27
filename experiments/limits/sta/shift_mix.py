"""Vary the grouping of the four product terms along the zero-fill boundary."""

from itertools import product, permutations
from shift_decode import generate_one


def mixed(order, inv, bound, gate, fold):
    v = generate_one((0, 1, 2), 0, 0, 0, 0, 1)
    v = v.split("    assign z[7]")[0]
    for i in reversed(range(8)):
        pol = inv >> (0 if i < 4 else 1 if i == 4 else 2) & 1
        terms = []
        for j in order:
            if i + j >= 8:
                if pol:
                    terms.append(f"~dec[{j}]")
                continue
            term = f"(~dec[{j}] | in[{i + j}])" if pol else f"(dec[{j}] & in[{i + j}])"
            terms.append(term)
        op = " & " if pol else " | "
        expr = op.join(terms)
        if bound and i == 4:
            if bound == 1:
                expr = "ctrl[1] ? (ctrl[0] ? in[7] : in[6]) : (ctrl[0] ? in[5] : in[4])"
            else:
                expr = f"({op.join(terms[:2])}){op}({op.join(terms[2:])})"
        if fold and i < 4:
            v += f"    (* keep *) wire pair{i} = {op.join(terms[:2])};\n"
            expr = f"pair{i}{op}{op.join(terms[2:])}"
        v += f"    assign z[{i}] = {expr};\n"
    v += "    assign out[7:4] = z[7:4] & {4{~s}};\n"
    for i in range(4):
        term = [f"(~s & z[{i}]) | (s & z[{i + 4}])", f"(s | z[{i}]) & (~s | z[{i + 4}])"][gate]
        v += f"    assign out[{i}] = {term};\n"
    return v + "endmodule\n"


def generate(i):
    assert i == 1
    for a in product(list(permutations(range(4)))[::2], [0, 2, 4, 1, 3, 7], [0, 1], [0, 1], [0, 1]):
        if a[1] & 1 != a[3] and a[4]:
            continue
        yield "mix-" + "".join(map(str, a[0] + a[1:])), mixed(*a)
