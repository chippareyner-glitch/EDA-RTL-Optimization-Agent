"""Encode the idle and backpressured quotient states in the four-bit counter."""

from random import Random
from fold8 import build as fold

CASE = 8


def build(cut, flag, mode, polarity, keep, msb, order, hold, sub):
    s = fold(cut, flag, 0, mode, polarity, keep, msb, 2)
    s = s.replace("output reg res_valid", "output wire res_valid")
    a = s.index("    reg [3:0] cnt;")
    b = s.index("    wire hold_q", a)
    # progress codes are 1..7, plus two distinct final and waiting states.
    k = lambda n: "(* keep *) " if hold & n else ""
    finish = "state[0]" if order else "~state[0]"
    wait = "~state[0]" if order else "state[0]"
    step = "~state[3] & (|state[2:0])" if order else "|state[2:1] | (~state[3] & state[0])"
    idle = "~|state"
    retain = [
        "~rst & (res_valid | ((~|state) & ~opn_valid))",
        "~rst & ~(load | start_cnt)",
        "~rst & ~start_cnt & (res_valid | ~opn_valid)",
    ][sub]
    mid = f"""    reg [3:0] state;
    reg neg_r, neg_q;
    // 0 is idle, 1..7 shift, {8+order} finishes, {9-order} waits for the consumer.
    wire shifting = {step};
    wire last = state[3] & {finish};
    assign res_valid = state[3] & {wait};
    wire start_cnt = shifting | last;
    wire [3:0] cnt = {{last, state[3] ? 3'b0 : state[2:0]}};
    wire load = ({idle}) & opn_valid;
    {k(1)}wire initiate = ~rst & load;
    wire finish = ~rst & last;
    {k(2)}wire advance = ~rst & shifting;
    {k(4)}wire hold = {retain};
"""
    s = s[:a] + mid + s[b:]
    a = s.index("        cnt[3] <=")
    b = s.index("        if (rst) begin", a)
    one = "terminal" if order else "waiting"
    update = f"""        state[3] <= ~rst & (terminal | waiting);
        state[2:1] <= (rst | state[3]) ? 2'b00 : state[2:1] + state[0];
        state[0] <= initiate | (advance & ~state[0]) | (~rst & {one});
"""
    s = s[:a] + update + s[b:]
    return s.replace(
        "    always @(posedge clk)",
        """    wire terminal = &state[2:0];
    wire waiting = last | (res_valid & ~res_ready);
    always @(posedge clk)""",
    )


def generate():
    rng = Random(804)
    for _ in range(378):
        k = tuple(
            rng.choice(opts)
            for opts in (
                [3, 4, 4, 4, 5],
                [0, 0, 2, 3],
                [0, 0, 1, 2, 3, 3, 4],
                [0, 1],
                [0, 8, 8, 12, 16],
                range(4),
                [0, 1],
                range(8),
                range(3),
            )
        )
        yield k, build(*k)
