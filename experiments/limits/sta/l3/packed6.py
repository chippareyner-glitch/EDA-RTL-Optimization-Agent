"""Six logical write positions. The reset code clears the read mask without writing data."""

from functools import lru_cache
from itertools import product, permutations
from random import Random
from gray_stack import make as stack

CASE = 6


@lru_cache(None)
def cover(ones, zeros):
    if not ones:
        return (0, ())
    hit = ones & -ones
    options = []
    for cost, mask, expr in TERMS:
        if mask & hit and not mask & zeros:
            rem, rest = cover(ones & ~mask, zeros)
            options.append((cost + rem, (expr, *rest)))
    return min(options)


TERMS = []
for values in product([-1, 0, 1], repeat=4):
    terms = [("" if b else "~") + key for b, key in zip(values, ["u", "v", "w", "FULL"]) if b != -1]
    if not terms:
        continue
    mask = sum(
        1 << i for i in range(16) if all(b < 0 or (i >> j & 1) == b for j, b in enumerate(values))
    )
    TERMS.append((len(terms) + 1, mask, "(" + " & ".join(terms) + ")"))


def model(order, alias, inv, combine):
    # D0..3 occupy four codes, D4 reuses one with FULL asserted.
    # Synchronous reset has a separate address, FULL is deliberately held.
    state = (*order, alias + 8, 0, 8)
    score = 0

    def term(bits, weight=1):
        nonlocal score
        bits = list(bits)
        bits.append(bits[-1])
        ones = sum(1 << k for k, b in zip(state, bits) if b == 1)
        zeros = sum(1 << k for k, b in zip(state, bits) if b == 0)
        if not ones:
            return "(EMPTY & full_now)"
        if not zeros:
            return "(~EMPTY | ~full_now)"
        a, form = cover(ones, zeros)
        b, opp = cover(zeros, ones)
        invert = b < a or (b == a and inv)
        score += min(a, b) * weight
        return ("~" if invert else "") + "(" + " | ".join(opp if invert else form) + ")"

    dec = [term([int(j == i) for j in range(6)]) for i in range(4)]
    empty = term([1, 0, 0, 0, 0, 1])
    dec[0] = term([1, 0, 0, 0, None, 0])
    read3 = term([0, 0, 0, 1, None, 0], 0) if not combine else dec[3]
    transitions = []
    for j in range(3):
        push = term((x >> j & 1 for x in (*order[1:], alias, alias, order[1])), 0.9)
        pop = term((x >> j & 1 for x in (order[0], *order, order[0])), 0.9)
        transitions.append((push, pop))
    full = term([0, 0, 0, 1, 1, 0])
    return score, dec, empty, read3, transitions, full


def build(order, alias, inv, combine, hold):
    score, dec, empty, read3, transitions, full = model(order, alias, inv, combine)
    original = stack((1, 2, 3), 3, 0, 0, 0)
    header = original.split("    reg [1:0] ptr;")[0]
    text = header + f"""    // Zero address is reserved for reset. No slot is selected in that state.
    reg u,v,w;
    assign EMPTY = {empty};
    wire full_now = FULL & ~EMPTY;
    wire [3:0] select_slot = {{{', '.join(dec[::-1])}}};
    wire [3:0] pos = {{full_now, full_now | select_slot[3],
                      full_now | (|select_slot[3:2]), ~EMPTY}};
    reg [3:0] slot0, slot1, slot2, slot3;
    reg read_valid;
    {'(* keep *) ' if hold else ''}wire write_en = EN & ~RW & ~Rst;
    wire [3:0] word = ({{4{{select_slot[0]}}}} & slot0) |
                      ({{4{{select_slot[1]}}}} & slot1) |
                      ({{4{{select_slot[2]}}}} & slot2) |
                      ({{4{{{read3}}}}} & slot3);
    assign dataOut = read_valid ? word : 4'hx;
    always @(posedge clk) begin
        if (write_en && EMPTY) slot0 <= dataIn;
        if (write_en && select_slot[1]) slot1 <= dataIn;
        if (write_en && select_slot[2]) slot2 <= dataIn;
        if (write_en && select_slot[3]) slot3 <= dataIn;
        if (EN) begin
            if (Rst) begin
                {{w,v,u}} <= 0;
                read_valid <= 1'b1;
            end else begin
"""
    for name, (push, pop) in zip("uvw", transitions):
        text += f"                {name} <= RW ? {pop} : {push};\n"
    return text + f"""                FULL <= RW ? (EMPTY & full_now) : {full};
                read_valid <= RW & ~EMPTY;
            end
        end
    end
endmodule
"""


def generate():
    options = []
    for order in permutations(range(1, 8), 4):
        if order[0] not in (1, 3, 7):
            continue
        for alias in order:
            score = model(order, alias, 0, 1)[0]
            options.append((score, order, alias))
    rnd = Random(101)
    for _, o, a in sorted(options)[:65] + rnd.sample(sorted(options)[65:380], 32):
        for flag in range(3):
            k = (o, a, flag == 1, flag != 0, flag != 2)
            yield k, build(*k)
