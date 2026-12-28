"""Use three occupancy thresholds and independently qualified transitions."""

from random import Random
from free6 import build as base

CASE = 6


def build(inv, zero, keep, mode, ctrl, up, low, mux, ff, flag, top):
    s = base(1, inv, zero, 0, 0, 0, keep, mode, 0, ctrl)
    a = s.index("        if (EN) begin")
    s = s[:a]
    k = lambda i: "(* keep *) " if keep >> i & 1 else ""
    if ff:
        s = s.replace("output reg FULL", "output FULL").replace(
            "    assign EMPTY", "    reg f;\n    assign FULL = ~f;\n    assign EMPTY"
        )
    if ctrl:
        s = s.replace("wire full_now = FULL & levels[0];", f"wire full_now = FULL & levels[{ctrl}];")
    if mux:
        s = s.replace(
            "    always @(posedge clk)",
            f"""    {k(4)}wire push = EN & ~Rst & ~RW;
    {k(5)}wire pull = EN & ~Rst & RW;
    always @(posedge clk)""",
        )
    init = [
        "(levels[0] | ~levels[1])",
        "(levels[0] | ~levels[2])",
        "(levels[1] | ~levels[2])",
        "(~full_now | levels[0])",
    ][up]
    high = ["full_now", "(FULL & levels[0])", "(FULL & levels[2])"][top]
    nxt = [(init, "levels[1]"), ("levels[0]", "levels[2]"), ("levels[1]", high)]
    if mux:
        for i, (x, y) in enumerate(nxt):
            e = [
                None,
                f"(push & {x}) | (pull & {y}) | (~EN & levels[{i}])",
                f"(~EN & levels[{i}]) | (EN & ~Rst & (RW ? {y} : {x}))",
                f"EN ? (~Rst & (RW ? {y} : {x})) : levels[{i}]",
            ][mux]
            if inv >> i & 1:
                e = f"~({e})"
            s += f"        state[{i}] <= {e};\n"
    else:
        s += f"""        if (EN)
            state <= (Rst ? 3'd0 : (RW ? {{{high},levels[2:1]}} : {{levels[1:0],{init}}})) ^ 3'd{inv};
"""
    cold = [
        "(EMPTY & full_now)",
        "(EMPTY & levels[1])",
        "(EMPTY & levels[2])",
        "(~levels[1] & levels[2])",
    ][low]
    e = [
        f"RW ? {cold} : levels[2]",
        f"(~RW | EMPTY) & levels[2]",
        f"(~RW & levels[2]) | {cold}",
        "(~RW | ~levels[1]) & levels[2]",
    ][flag]
    f = "f" if ff else "FULL"
    e = f"~({e})" if ff else e
    return s + f"""        if (EN && !Rst) {f} <= {e};
        if (EN) read_valid <= Rst | pop;
    end
endmodule
"""


def generate():
    rng = Random(604)
    for _ in range(480):
        k = tuple(
            rng.choice(q)
            for q in (
                [0, 0, 0, 1, 2, 3, 4, 5, 6, 7],
                [0, 1, 3, 3, 4, 5, 6],
                range(64),
                [0, 0, 0, 1, 2],
                range(3),
                range(4),
                range(4),
                [0, 1, 1, 1, 2, 3],
                range(2),
                range(4),
                range(3),
            )
        )
        yield k, build(*k)
