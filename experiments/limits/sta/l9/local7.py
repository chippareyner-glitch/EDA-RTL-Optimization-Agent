"""Tune the critical path of each small adder separately from cross-block correction."""

from random import Random
from block7 import build as old

CASE = 7
HYPOTHESIS = "固定八个局部和和跨块修正方式，改变块内进位的断点、生成项及传播路径。"
GUARD = "每个局部和都要保留最高进位。传播项若由寄存器保存，必须与局部和来自同一拍。"
WIN = "锁定块内进位形状，再看跨块选择器是否成为最长路径。"
MISS = "保留块内设计，尝试改变下一拍进位修正或寄存器写回。"


def build(boundary, span, style, mask, group, prop, keep, reg, fold):
    s = old([8] * 8, 3, 8, 0, 2, 1, 2, reg, [1, 1, 2, 1, 2], 124, fold)
    x = s.index("                if (i % 3 == 2")
    y = s.index("            end\n            assign sum", x)
    attr = lambda j: "(* keep *) " if (keep >> j) & 1 else ""
    cg = [
        "g[L+t] | (p[L+t] & c[t])",
        "p[L+t] ? c[t] : x[L+t]",
        "p[L+t] ? c[t] : y[L+t]",
        "g[L+t] | ((x[L+t] | y[L+t]) & c[t])",
    ][group]
    pg = ["&p[i:L]", "&(x[i:L] | y[i:L])"][prop]
    expr = ["gg | (pg & carry[L])", "pg ? carry[L] : gg", "(pg & carry[L]) | gg"][style]
    assert not (style == 1 and prop)
    body = f"""                if (i == {boundary-1}) begin : group
                    localparam L = i+1-{span};
                    wire [{span}:0] c;
                    assign c[0] = 0;
                    genvar t;
                    for (t=0;t<{span};t=t+1) begin : prefix
                        assign c[t+1] = {cg};
                    end
                    {attr(0)}wire gg = c[{span}];
                    {attr(1)}wire pg = {pg};
                    assign carry[i+1] = {expr};
                end else begin : simple
                    localparam [7:0] USE_G = 8'h{mask:02x};
                    if (USE_G[i]) assign carry[i+1] = g[i] | (p[i] & carry[i]);
                    else assign carry[i+1] = p[i] ? carry[i] : x[i];
                end
"""
    return s.replace(s[x:y], body)


def generate():
    for mask in range(0, 256, 2):
        if mask & 32:
            continue
        k = (6, 3, 0, mask, 0, 0, 1, 7, 16)
        yield k, build(*k)
    r = Random(978)
    for _ in range(213):
        boundary = r.choice([5, 6, 6, 6, 6, 7])
        style = r.choice([0, 0, 0, 1, 2])
        k = (
            boundary,
            r.choice([2, 3, 3, 3, 4]),
            style,
            r.choice([0, 0, 0, r.randrange(256)]),
            r.choice([0, 0, 1, 2, 3]),
            r.choice([0, 0, 0, 1]) if style != 1 else 0,
            r.choice([0, 1, 1, 1, 3]),
            r.choice([3, 7, 7, 7, 15, 23]),
            r.choice([0, 16, 16, 16, 80]),
        )
        yield k, build(*k)
