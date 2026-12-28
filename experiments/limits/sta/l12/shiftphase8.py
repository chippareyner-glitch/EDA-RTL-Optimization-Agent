"""Enumerate the valid length-eight walks of a four-bit shift register."""

from itertools import product
from random import Random
from idlephase8 import build as idle

CASE = 8
HYPOTHESIS = "将忙标记也并入移位寄存器，搜索从零出发、八拍后回零的四位编码和反馈方程。"
GUARD = "八个非零码互异。空闲码为零，末拍码为 8，反馈在每个可达码核对，未用状态解码为 X。"
WIN = "仅为可达状态合并反馈项，把译码计数留作形式验证的观察点。"
MISS = "直接移位虽省了忙标记的更新逻辑，但忙状态重新译码增加了开销。"


def walks():
    for bits in product(range(2), repeat=4):
        states = [0, 1]
        for b in (*bits, 0, 0, 0):
            states.append((states[-1] * 2 + b) % 16)
        if len(set(states)) == 9:
            yield states


def covers(states):
    # The load input handles 0 -> 1. Minimize the feedback for all later shifts.
    target = {v for v, w in zip(states[1:], states[2:]) if w & 1}
    terms = []
    for mask in range(1, 16):
        for on in range(1, 16):
            if on & ~mask:
                continue
            covered = {i for i in states if i & mask == on}
            if covered and covered <= target:
                terms.append((covered, mask, on))
    for i, (p, a, b) in enumerate(terms):
        for q, c, d in terms[i + 1 :]:
            if p | q == target and p != target and q != target:
                yield [[a, b], [c, d]]


def build(states, cubes, form, style, control, keep):
    s = idle(0, 3, 0, 1, 1, 4, 1)
    a = s.index("    // Shift through")
    b = s.index("    wire load =")

    def term(mask, on):
        return (
            "("
            + " & ".join(
                ("" if on >> i & 1 else "~") + f"phase[{i}]" for i in range(4) if mask >> i & 1
            )
            + ")"
        )

    feedback = " | ".join(term(m, x) for m, x in cubes)
    assert [int(any(v & m == x for m, x in cubes)) for v in states] == [0] + [
        t & 1 for t in states[2:]
    ] + [0]
    dec = "\n".join(f"            4'd{v}: cnt = 4'd{i};" for i, v in enumerate(states))
    attr = lambda j: "(* keep *) " if keep >> j & 1 else ""
    active = ["|phase", "phase[3] | moving"][control & 1]
    last = ["phase[3] & ~moving", "phase == 4'd8"][control >> 1]
    s = s[:a] + f"""    reg [3:0] phase;
    {attr(0)}wire moving = |phase[2:0];
    {attr(1)}wire start_cnt = {active};
    {attr(2)}wire feedback = {feedback};
    // Decode the logical iteration for state comparison.
    reg [3:0] cnt;
    always @* begin
        case (phase)
{dec}
            default: cnt = 4'bxxxx;
        endcase
    end
    reg neg_r, neg_q;
    wire last = {last};
""" + s[b:]
    s = s.replace("rst | tag | initiate", "rst | start_cnt | initiate")
    a = s.index("        tag <=")
    b = s.index("        res_valid <=")
    low = [
        "initiate | (~rst & feedback)",
        "initiate | (advance & feedback)",
        "~rst & (load | feedback)",
    ][form]
    sh = ["~rst", "advance"][style]
    return s[:a] + f"""        phase[3:1] <= phase[2:0] & {{3{{{sh}}}}};
        phase[0] <= {low};
""" + s[b:]


def generate():
    r = Random(824)
    for states in walks():
        pairs = sorted(covers(states), key=lambda c: sum(t[0].bit_count() for t in c))
        for cubes in pairs[:7]:
            for form, style in product(range(3), range(2)):
                p = [states, cubes, form, style, 0, 0]
                yield p, build(*p)
        if pairs:
            for _ in range(17):
                p = [
                    states,
                    r.choice(pairs[:5]),
                    r.randrange(3),
                    r.randrange(2),
                    r.randrange(4),
                    r.randrange(8),
                ]
                yield p, build(*p)
