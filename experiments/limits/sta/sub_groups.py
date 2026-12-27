"""Use different skip group sizes for the magnitude and sign paths."""

from sub3 import new
from itertools import product


def build(w, cmp, fold, first, style):
    v = new(w, cmp, 0, fold, 0)
    v = v.replace("    wire [M-1:0] u = A ^ {M{same}};\n", "")
    if first:
        v = v.replace(f"if ((i+1) % {w} == 0)", f"if (i >= {first} && (i+1-{first}) % {w} == 0)")
    if style in (1, 2):
        v = v.replace("assign local_cmp[0] = A[L];", "assign local_cmp[0] = 1'b0;")
        v = v.replace("x[L+j] ? A[L+j] : local_cmp[j]", "(x[L+j] & A[L+j]) | (~x[L+j] & local_cmp[j])")
        v = v.replace("(|x[i:L]) ? local_gt : gt[L]", "local_gt | ((~|x[i:L]) & gt[L])")
        v = v.replace("x[i] ? A[i] : gt[i]", "(x[i] & A[i]) | (~x[i] & gt[i])")
    if style == 2:
        v = v.replace("(* keep *) wire next_k", "wire next_k")
    if style == 3:
        v = v.replace("x[L+j] ? A[L+j] : local_cmp[j]", "x[L+j] ? ~B[L+j] : local_cmp[j]").replace(
            "x[i] ? A[i] : gt[i]", "x[i] ? ~B[i] : gt[i]"
        )
    if style == 4:
        v = v.replace("assign k[0] = 1'b0;", "assign k[0] = same;")
        v = (
            v.replace(" : B[L+j]", " : A[L+j]")
            .replace(" : B[i]", " : A[i]")
            .replace("= B[L];", "= A[L];")
        )
        v = v.replace("mag = x ^", "mag = p ^")
    return v


def generate(i):
    assert i == 3
    for a in product([4, 5, 6, 7, 8], [6, 8, 10, 12, 16, 40], [0, 1], [0, 3], [0, 1, 2, 3, 4]):
        if a[2] and a[4] not in (0, 4):
            continue
        yield "sg-" + "-".join(map(str, a)), build(*a)
