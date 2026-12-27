"""Factor the rounding mode off the wide prefix and share first-bit terms."""

from random import Random
from skip2 import build as skip

CASE = 2


def build(a, b, ctrl, lsb, mask, style, start, low, sgn):
    s = skip(a, b, 3, lsb, mask, 0, 0, 0, style, 0)
    # With x[0] set, nearest-even and nearest-away have the same carry.
    # The directed modes only depend on the nonzero residue and sign.
    expr = [
        "m1 ? ((r | s) & (m0 ^ sign_i)) : (~m0 & r)",
        "(r | s) & (m1 ? (m0 ^ sign_i) : (r & ~m0))",
        "(m1 & (m0 ^ sign_i) & (r | s)) | (~m0 & ~m1 & r)",
        "((m0 ^ sign_i) | ~m1) & (r | s) & (m1 | (~m0 & r))",
        "(~m0 & (m1 ? sign_i : r) | (m0 & m1 & ~sign_i)) & (r | s)",
        "m1 ? ((m0 & ~sign_i) | (~m0 & sign_i)) & (r | s) : (~m0 & r)",
        "(~m0 & ~m1 & r) | ((r | s) & ((m1 & m0 & ~sign_i) | (m1 & ~m0 & sign_i)))",
        "(m1 & (r | s)) ? (m0 ^ sign_i) : (r & ~m0)",
    ][ctrl]
    i = s.index("wire advance = ")
    s = s[:i] + f"wire advance = {expr}" + s[s.index(";", i) :]
    if start:
        s = s.replace("wire first = x[0] & advance;", "(* keep *) wire first = x[0] & advance;")
    for j, pos in enumerate((a, b)):
        if low >> j & 1:
            s = s.replace(f"prop{pos} = &x[{pos-1}:1]", f"prop{pos} = &x[{pos-1}:0]")
            s = s.replace(f"first & prop{pos}", f"advance & prop{pos}")
    if sgn:
        target = ["", "(~m2 & m1 & ~m0)", "(~illegal & m1 & ~m0)"][sgn]
        s = s.replace("(rnd_mode_i == 3'b010)", target)
    return s


def generate():
    rng = Random(754)
    for _ in range(536):
        k = tuple(
            rng.choice(opts)
            for opts in (
                [7, 7, 7, 8, 8, 9],
                [16, 17, 17, 17, 18, 18, 19],
                range(8),
                [0, 1, 1, 1, 2, 3],
                [1, 2, 2, 2, 3],
                [0, 0, 0, 0, 1, 2, 3, 4, 6, 7],
                [0, 0, 1],
                [0, 0, 0, 1, 2, 3],
                range(3),
            )
        )
        yield k, build(*k)
