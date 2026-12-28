"""An unused occupancy code suppresses every read select on reset."""

from random import Random
from ports6 import build as ports

CASE = 6


def build(index, inv, alt, flag, mode, keep, pin, order, wr):
    s = ports(0, 0, 0, 1, 2, 1, 6, [0, 1, 2, 3], 0, 0, 0, 0)
    a = s.index("    reg [2:0] state")
    b = s.index("    reg [3:0] slot0")
    k = lambda j: "(* keep *) " if keep >> j & 1 else ""
    value = 1 << index
    defs = f"""    // {value:03b} is a second empty code. Only that code suppresses all reads.
    reg [2:0] state;
    wire [2:0] bits = state ^ 3'd{inv};
    assign EMPTY = ~bits[0];
    {k(0)}wire [2:0] levels = {{bits[2]{' & bits[0]' if index==2 else ''}, bits[1]{' & bits[0]' if index==1 else ''}, bits[0]}};
    wire full_now = FULL & levels[{alt}];
    wire [3:0] pos = {{full_now, levels}};
"""
    s = s[:a] + defs + s[b:]
    a = s.index("    (* keep *) wire rd1")
    b = s.index("    assign dataOut")
    sel = [f"(EMPTY & ~bits[{index}])", "(bits[0] & ~bits[1])", "(levels[1] & ~bits[2])", "levels[2]"]
    defs = ""
    for i in range(4):
        defs += f"    {k(i+1)}wire sel{i} = {sel[i]};\n"
    expr = [f"({{4{{sel{i}}}}} & slot{i})" for i in order]
    if pin:
        defs += f"    {k(5)}wire [3:0] left = ~({expr[0]} | {expr[1]});\n"
        defs += f"    {k(5)}wire [3:0] right = ~({expr[2]} | {expr[3]});\n"
        defs += "    wire [3:0] word = ~(left & right);\n"
    else:
        defs += "    wire [3:0] word = " + " |\n                      ".join(expr) + ";\n"
    s = s[:a] + defs + s[b:]
    s = s.replace("EN & (Rst | EMPTY)", "EN & EMPTY").replace("({4{~Rst}} & dataIn)", "dataIn")
    for i in range(1, 3):
        if wr >> i & 1:
            s = s.replace(f"w{i} = EN & ~levels[{i}]", f"w{i} = EN & ~bits[{i}]")
    a = s.index("        if (EN)\n")
    init = ["(levels[0] | ~levels[2])", "(levels[1] | ~levels[2])", "(levels[0] | ~levels[1])"][mode]
    f = [
        "(~RW & levels[2]) | (EMPTY & full_now)",
        "(~RW | EMPTY) & levels[2]",
        "RW ? (EMPTY & levels[2]) : levels[2]",
        "(~RW | ~levels[1]) & levels[2]",
    ][flag]
    return s[:a] + f"""        if (EN)
            state <= (Rst ? 3'd{value} : (RW ? {{full_now,levels[2:1]}} : {{levels[1:0],{init}}})) ^ 3'd{inv};
        if (EN && !Rst) FULL <= {f};
        if (EN) read_valid <= Rst | pop;
    end
endmodule
"""


def generate():
    r = Random(663)
    for _ in range(421):
        k = tuple(
            r.choice(q)
            for q in (
                [1, 2],
                [0, 0, 0, 0, 1, 2, 3, 4, 5, 6, 7],
                range(3),
                range(4),
                range(3),
                range(64),
                range(2),
                [[0, 1, 2, 3], [0, 3, 1, 2], [0, 2, 1, 3]],
                [0, 2, 4, 6, 6],
            )
        )
        yield k, build(*k)
