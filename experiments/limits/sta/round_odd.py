"""For an odd magnitude the nearest modes both increment on a guard bit of one."""

from round_lsb import make
from itertools import product


def build(cut, ctrl, low, attr, high):
    v = make(cut, 5, 1, 1, attr)
    a = v.index("    wire even_mode")
    b = v.index("    wire [DAT_WIDTH-1:0] y;")
    advance = [
        "m1 ? ((r | s) & (m0 ^ sign_i)) : (~m0 & r)",
        "(m1 & (m0 ^ sign_i) & (r | s)) | (~m0 & ~m1 & r)",
        "m0 ? (m1 & ~sign_i & (r | s)) : (m1 ? ((r | s) & sign_i) : r)",
        "(m1 & ((m0 & ~sign_i) | (~m0 & sign_i)) & (r | s)) | (~m1 & ~m0 & r)",
    ][ctrl]
    v = (
        v[:a]
        + f"""    wire advance = {advance};
    wire up = advance & (m2 | m1 | s | x[0]);
"""
        + v[b:]
    )
    a = v.index("        assign y[0]")
    b = v.index("wire hi =", a)
    form = [
        "x[0] ^ up",
        "(x[0] & ~advance) | (~x[0] & up)",
        "advance ? (~x[0] & (s | m1 | m2)) : x[0]",
        "x[0] ? ~advance : (advance & (s | m1 | m2))",
    ][low]
    keep = lambda k: "(* keep *) " if k & attr else ""
    v = (
        v[:a]
        + f"""        assign y[0] = {form};
        {keep(1)}wire first = x[0] & advance;
        {keep(2)}"""
        + v[b:]
    )
    if high:
        v = v.replace("wire hi = first &", "wire hi = advance &").replace(
            f"(&x[{cut - 1}:1]);", f"(&x[{cut - 1}:0]);"
        )
    return v


def generate(i):
    assert i == 2
    for a in product([8, 9, 10, 11, 12, 13], range(4), range(4), [2, 3], [0, 1]):
        yield "odd-" + "-".join(map(str, a)), build(*a)
