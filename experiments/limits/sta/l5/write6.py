"""Share push/pop control between the encoded pointer and all four stack slots."""

from random import Random
from slot6 import build as slot

CASE = 6


def build(inv, wr, full, keep, form, style, reverse, masked, invert, pos, flag):
    v = slot(inv, wr, full, 0, keep, 0, form, style, reverse)
    # Occupancy 3 and 4 both select address 2. Only writes need to distinguish them.
    enables = [
        "",
        "write_en & select_slot[1]",
        "write_en & select_slot[2]",
        "can_write & (ptr == 2'd2)",
    ]
    if pos:
        enables[3] = [
            "",
            "write_en & select_slot[3]",
            "(write_en & ptr[1]) & ~(ptr[0] | FULL)",
            "(write_en & ~ptr[0]) & (ptr[1] & ~FULL)",
        ][pos]
    a = v.index("        if (write_en & select_slot[1])")
    b = v.index("        if (EN)", a)
    body = ""
    defs = ""
    for i in range(1, 4):
        en = enables[i]
        if masked >> (i - 1) & 1:
            polarity = "~" if invert >> (i - 1) & 1 else ""
            defs += f"    (* keep *) wire sel{i} = {polarity}({en});\n"
            en = polarity + f"sel{i}"
        body += f"        slot{i} <= ({en}) ? dataIn : slot{i};\n"
    v = v[:a] + body + v[b:]
    v = v.replace("    always @(posedge clk)", defs + "    always @(posedge clk)")
    # A read always leaves the stack non-full. EMPTY & full_now retains
    # the original unknown value on an uninitialised stack.
    if flag:
        v = v.replace(
            "RW ? (EMPTY & full_now) : ((~ptr[0] & ptr[1]))",
            ["", "(~RW | EMPTY) & (~ptr[0] & ptr[1])", "(~RW | ~ptr[1]) & (~ptr[0] & ptr[1])"][flag],
        )
    return v


def generate():
    rng = Random(681)
    for _ in range(495):
        k = tuple(
            rng.choice(opts)
            for opts in (
                [0, 1, 2, 3, 3],
                [0, 1, 2, 2, 3],
                [1, 1, 2, 3],
                [0, 1, 2, 4, 8, 8, 9, 10, 12, 15],
                [0, 1, 2, 2, 3],
                [0, 0, 0, 0, 2, 3],
                [0, 1],
                [1, 2, 3, 4, 5, 6, 7, 7],
                range(8),
                [0, 0, 1, 2, 3],
                [0, 0, 0, 1, 2],
            )
        )
        yield k, build(*k)
