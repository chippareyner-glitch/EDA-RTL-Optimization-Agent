"""Only the opposite-sign case uses the comparator, where x and p coincide."""

from itertools import product
from random import Random
from sub_groups import build as group

CASE = 3


def build(w, first, cut, operand, shared, form, hold):
    s = group(w, 40, 1, first, 4 if operand else 0)
    b = s.index("    wire [M:0] gt;")
    ctrl = "p" if shared else "x"
    # With p true either A or ~B is the correct bit when signs differ.
    choice = "A[i]" if form == 0 else "~B[i]"
    gt = f"""    // gt only matters for opposite signs. At a differing bit, A equals ~B.
    wire [M:0] gt;
    assign gt[0] = 0;
    for (i=0; i<M; i=i+1) begin : compare
        assign gt[i+1] = {ctrl}[i] ? {choice} : gt[i];
    end
    wire greater = gt[M];
"""
    if cut:
        gt = f"""    // A high group can bypass the low group if any of its bit pairs differ.
    localparam CUT = M>{cut} ? M-{cut} : 1;
    wire [M:0] gt;
    assign gt[0] = 0;
    for (i=0; i<M; i=i+1) begin : compare
        if (i==CUT) assign gt[i+1] = {choice};
        else assign gt[i+1] = {ctrl}[i] ? {choice} : gt[i];
    end
    wire greater = (|({ctrl} >> CUT)) ? gt[M] : gt[CUT];
"""
    s = s[:b] + gt + s[s.index("    wire nonzero") :].replace("gt[M]", "greater")
    if hold & 1:
        s = s.replace("(* keep *) wire next_k", "wire next_k")
    if hold & 2:
        s = s.replace(
            "            wire t =", "            (* keep *) wire pass = &p[H:L];\n            wire t ="
        ).replace("(&p[H:L]) ?", "pass ?")
    return s


def generate():
    options = list(
        product(
            [3, 4, 4, 5, 6],
            [0, 1, 2, 3, 4],
            [0, 0, 9, 13, 16],
            [0, 1],
            [0, 1],
            [0, 1],
            [0, 0, 1, 2, 3],
        )
    )
    for k in Random(611).sample(options, 310):
        yield k, build(*k)
