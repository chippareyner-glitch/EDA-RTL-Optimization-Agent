"""Use implication between successive occupancy flags to factor push and pop transitions."""

from random import Random
from ports6 import build as ports

CASE = 6


def build(zero, ctrl, mid, flag, mask, flip, hold, enable, pin, style, reset):
    s = ports(0, 0, zero, 1, 2, 1, mask, [0, 1, 2, 3], flip, pin, hold, 0)
    a = s.index("        if (EN)\n")
    s = s[:a]
    # The empty/full constants needed on a push/pop are expressed with
    # adjacent flags to preserve the unknown pointer before the first reset.
    lo = [
        "levels[1] | (~RW & ~levels[2])",
        "(~RW & ~levels[2]) | levels[1]",
        "RW ? levels[1] : (levels[0] | ~levels[2])",
        "levels[1] | (~RW & (levels[0] | ~levels[2]))",
    ][ctrl]
    m = [
        "RW ? levels[2] : levels[0]",
        "(RW & levels[2]) | (~RW & levels[0])",
        "(levels[0] & (~RW | levels[2]))",
    ][mid]
    hi = ["levels[1] & (~RW | FULL)", "RW ? full_now : levels[1]", "(levels[1] & ~RW) | full_now"][
        style
    ]
    f = [
        "levels[2] & (~RW | EMPTY)",
        "levels[2] & (~RW | ~levels[1])",
        "(~RW & levels[2]) | (EMPTY & full_now)",
        "(~RW & levels[2]) | (EMPTY & levels[1])",
    ][flag]
    names = ["lo", "middle", "hi", "next_full"]
    defs = ""
    for j, expr in enumerate([lo, m, hi, f]):
        k = "(* keep *) " if enable >> j & 1 else ""
        defs += f"    {k}wire {names[j]} = {expr};\n"
    s = s.replace("    always @(posedge clk)", defs + "    always @(posedge clk)")
    if reset == 0:
        s += "        if (EN) state <= Rst ? 3'd0 : {hi,middle,lo};\n"
    elif reset == 1:
        s += "        state <= ({3{EN & ~Rst}} & {hi,middle,lo}) | ({3{~EN}} & state);\n"
    else:
        s += "        if (EN) state <= {3{~Rst}} & {hi,middle,lo};\n"
    return s + """        if (EN && !Rst) FULL <= next_full;
        if (EN) read_valid <= Rst | pop;
    end
endmodule
"""


def generate():
    r = Random(662)
    for _ in range(512):
        k = tuple(
            r.choice(q)
            for q in (
                [0, 0, 1, 3, 3, 4, 5, 6],
                [0, 1, 2, 3],
                range(3),
                range(4),
                [6, 6, 6, 6, 14, 0],
                [0, 0, 4, 4, 2, 6],
                [0, 0, 0, 1, 8, 15],
                range(16),
                [0, 0, 1, 2],
                range(3),
                range(3),
            )
        )
        yield k, build(*k)
