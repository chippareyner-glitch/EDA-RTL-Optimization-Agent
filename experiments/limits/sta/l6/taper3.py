"""Taper the last carry groups so late result bits reach the zero test earlier."""

from random import Random
from sign3 import build as sign

CASE = 3


def build(widths, cut, cmp, adjust, sign_mode, zero, seed, hold, op):
    s = sign(4, 3, cut, cmp, 3, adjust, sign_mode, zero)
    a = s.index("        if (i >= 3")
    b = s.index("        end else begin : bit_carry", a)
    end = widths[0]
    boundaries = {}
    for width in widths[1:]:
        end += width
        if width >= 3 and end < 31:
            boundaries.setdefault(width, []).append(end)
    conditions = {
        w: " || ".join(f"(i+1 == {n})" for n in indexes) for w, indexes in boundaries.items()
    }
    codes = " || ".join(f"({v})" for v in conditions.values())
    size = "".join(f"({v}) ? {w} : " for w, v in conditions.items()) + "1"
    k = lambda bit: "(* keep *) " if hold & bit else ""
    start = ["B[L]", "1'b0", "1'b1", "((L % 2) == 0)"][seed]
    select = [
        "pass ? k[L] : t",
        "t | (pass & k[L])",
        "t & (~pass | k[L])",
        "((L % 2) == 0) ? (t & (~pass | k[L])) : (t | (pass & k[L]))",
    ][seed]
    body = f"""        if ({codes}) begin : block
            localparam W = {size};
            localparam L = i+1-W, H = i;
            wire [W:0] chain;
            assign chain[0] = {start};
            for (j=0; j<W; j=j+1) begin : chain_bit
                assign chain[j+1] = p[L+j] ? chain[j] : B[L+j];
            end
            {k(1)}wire pass = &p[H:L];
            {k(2)}wire t = chain[W];
            wire next_k = {select};
            assign k[i+1] = next_k;
"""
    s = s[:a] + body + s[b:]
    if op:
        s = s.replace("assign k[0] = 1'b0;", "assign k[0] = same;")
        s = (
            s.replace(" : B[L+j]", " : A[L+j]")
            .replace(" : B[i]", " : A[i]")
            .replace("= B[L];", "= A[L];")
        )
        s = s.replace("mag = x ^", "mag = p ^")
    return s


def generate():
    r = Random(636)
    for _ in range(434):
        widths = [r.choice([2, 3, 3, 3, 4, 4])]
        while sum(widths) < 27:
            widths.append(r.choice([4, 4, 4, 5, 5, 6] if sum(widths) < 19 else [3, 3, 4, 4, 5]))
        k = (widths,) + tuple(
            r.choice(q)
            for q in (
                [12, 13, 14, 14, 15, 16],
                range(2),
                [0, 0, 1, 2],
                range(6),
                range(4),
                [0, 0, 0, 1, 2, 3],
                [0, 1, 1, 1, 3],
                [0, 0, 0, 1],
            )
        )
        yield k, build(*k)
