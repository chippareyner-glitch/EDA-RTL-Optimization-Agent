"""Share three state bits between five depths and two reset states."""

from packed6 import cover
from itertools import permutations
from functools import lru_cache
from random import Random

CASE = 6


@lru_cache(None)
def circuit(codes, inv, share):
    # 000 and 100 are reset (empty with the old value of FULL).
    # For those codes the low two bits force each read select low even
    # when FULL was unknown. The fourth depth may alias a read address.
    states = (*codes, 0, 4)
    cost = 0

    def logic(values):
        nonlocal cost
        ones = sum(1 << i for i, v in zip(states, values) if v == 1)
        zeros = sum(1 << i for i, v in zip(states, values) if v == 0)
        pos = cover(ones, zeros)
        neg = cover(zeros, ones)
        if not ones or not zeros:
            raise ValueError("constant state transition")
        invert = pos[0] > neg[0] or (inv and pos[0] == neg[0])
        n, terms = neg if invert else pos
        cost += n
        return ("~" if invert else "") + "(" + " | ".join(terms) + ")"

    empty = logic([1, 0, 0, 0, 0, 1, 1])
    # Explicit stale flag to handle a reset from uninitialized state.
    full = logic([0, 0, 0, 0, 1, 0, 1])
    write = [empty] + [logic([int(i == j) for i in range(7)]) for j in range(1, 4)]
    read = [
        logic([int(i == j) for i in range(4)] + [None, 0, 0]) if j == 0 or not share else write[j]
        for j in range(4)
    ]
    next_state = []
    for bit in range(3):
        push = logic([i >> bit & 1 for i in (*codes[1:], codes[4], codes[1], codes[1])])
        pop = logic([i >> bit & 1 for i in (codes[0], *codes[:4], codes[0], codes[0])])
        next_state.append((push, pop))
    return cost, empty, full, write, read, next_state


def build(codes, inv, share, hold):
    cost, empty, full, write, read, trans = circuit(tuple(codes), inv, share)
    k = lambda n: "(* keep *) " if n & hold else ""
    return f"""module LIFObuffer (
    input [3:0] dataIn, input RW, input EN, input Rst, input clk,
    output EMPTY, output FULL, output [3:0] dataOut
);
    // Reset encodes the old FULL in w and suppresses every read slot.
    // Depths zero through four use codes {', '.join(map(str,codes))}.
    reg u, v, w, read_valid;
    reg [3:0] slot0, slot1, slot2, slot3;
    assign EMPTY = {empty};
    assign FULL = {full};
    wire full_now = FULL & ~EMPTY;
    wire [3:0] select_slot = {{{', '.join(reversed(write))}}};
    wire [3:0] pos = {{full_now, full_now | select_slot[3],
                      full_now | (|select_slot[3:2]), ~EMPTY}};
    {k(1)}wire write_en = EN & ~RW & ~Rst;
    {k(2)}wire [3:0] select_read = {{{', '.join(reversed(read))}}};
    wire [3:0] word = ({{4{{select_read[0]}}}} & slot0) |
                      ({{4{{select_read[1]}}}} & slot1) |
                      ({{4{{select_read[2]}}}} & slot2) |
                      ({{4{{select_read[3]}}}} & slot3);
    assign dataOut = read_valid ? word : 4'hx;
    always @(posedge clk) begin
        if (write_en && EMPTY) slot0 <= dataIn;
        if (write_en && select_slot[1]) slot1 <= dataIn;
        if (write_en && select_slot[2]) slot2 <= dataIn;
        if (write_en && select_slot[3]) slot3 <= dataIn;
        if (EN) begin
            if (Rst) begin
                {{w,v,u}} <= {{FULL,2'b00}};
                read_valid <= 1'b1;
            end else begin
                u <= RW ? {trans[0][1]} : {trans[0][0]};
                v <= RW ? {trans[1][1]} : {trans[1][0]};
                w <= RW ? {trans[2][1]} : {trans[2][0]};
                read_valid <= RW & ~EMPTY;
            end
        end
    end
endmodule
"""


def generate():
    opts = []
    for c in permutations([1, 2, 3, 5, 6, 7], 5):
        if c[0] in (2, 6):
            continue
        try:
            cost = circuit(c, 0, 1)[0]
        except ValueError:
            continue
        opts.append((cost, c))
    rng = Random(613)
    for _, codes in sorted(opts)[:90] + rng.sample(sorted(opts)[90:], 52):
        for j in [0, 1]:
            k = (codes, j, rng.randrange(2), rng.randrange(4))
            yield k, build(*k)
