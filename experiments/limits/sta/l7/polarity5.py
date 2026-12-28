"""Use the complemented generate from a three-input NAND directly in each half sum."""

from run7 import parent
from random import Random

CASE = 5


def build(neg, positive, half, order, mode, raw, ctrl, group):
    s = parent(5)
    a = s.index("    (* keep *) wire [7:0] g =")
    b = s.index("    // A nonzero")
    inputs = [
        "{8{more}} & data_out[7:0] & data_in",
        "data_in & data_out[7:0] & {8{more}}",
        "data_out[7:0] & {8{more}} & data_in",
    ][order]
    h = ["p ^ g", "p & ng", "~(np | g)", "ng ^ np"][half]
    defs = f"    wire [7:0] ng = ~({inputs});\n    wire [7:0] g = ~ng;\n"
    for name, mask in [("g", positive), ("ng", neg)]:
        if mask == 255:
            defs = defs.replace(f"wire [7:0] {name} =", f"(* keep *) wire [7:0] {name} =")
        elif mask:
            bits = ", ".join(f"{name}[{j}]" for j in range(7, -1, -1) if mask >> j & 1)
            defs += f"    (* keep *) wire [{mask.bit_count()-1}:0] tap_{name} = {{{bits}}};\n"
    defs += "    wire [7:0] np = ~(a | b);\n    wire [7:0] p = ~np;\n"
    defs += f"    wire [7:0] half_sum = {h};\n"
    s = s[:a] + defs + s[b:]
    if mode & 1:
        s = s.replace(
            "wire gen5 = (raw_p[4] & (g[4] | ((raw_p[3] & (g[3] | (g[2]))))));",
            "wire gen5 = g[4] | (raw_p[4] & (g[3] | (raw_p[3] & g[2])));",
        )
    if mode & 2:
        s = s.replace("wire gen8 = (p[7] & (g[7] | (g[6])));", "wire gen8 = g[7] | (p[7] & g[6]);")
    a = s.index("    assign c[1]")
    b = s.index("    wire [7:0] low")
    body = s[a:b]
    for j in range(1, 8):
        body = body.replace(f"raw_p[{j}]", f"p[{j}]")
        if raw >> j & 1:
            body = body.replace(f"p[{j}]", f"raw_p[{j}]")
    if group & 1:
        body = body.replace("&raw_p[4:2]", "&p[4:2]")
    if group & 2:
        body = body.replace("&p[7:6]", "&raw_p[7:6]")
    s = s[:a] + body + s[b:]
    if ctrl & 1:
        s = s.replace("more | (tail & ~valid_in)", "more | ~go")
    if ctrl & 2:
        s = s.replace("co & data_out[8]", "co & prev[8]")
    return s


def generate():
    r = Random(715)
    for i in range(256):
        k = (255 ^ i, i, 1, 0, 0, 30, 0, 0)
        yield k, build(*k)
    for _ in range(354):
        k = tuple(
            r.choice(q)
            for q in (
                [0, 255, 255, 63, r.randrange(256)],
                [0, 0, 255, 192, r.randrange(256)],
                range(4),
                [0, 0, 0, 1, 2],
                [0, 0, 0, 2, 3],
                [26, 30, 30, 30, 62, 94, 126],
                [0, 0, 0, 1, 2, 3],
                [0, 0, 0, 1, 2],
            )
        )
        yield k, build(*k)
