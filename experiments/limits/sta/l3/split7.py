"""Use two partial sums, correcting the high half over two clocks."""

from itertools import product
from random import Random
from pipeline import pipe

CASE = 7


def build(cut, w, keep, style, split, look):
    n = 64 - cut
    s = pipe((cut, n), w, 2, keep, 0, 0)
    if style & 1:
        s = s.replace("g[i] | (p[i] & carry[i])", "p[i] ? carry[i] : x[i]")
    if style & 2:
        s = s.replace("g[L+t] | (p[L+t] & c[t])", "p[L+t] ? c[t] : x[L+t]")
    if style == 3:
        s = s.replace("assign c[0] = 0;", "assign c[0] = x[L];").replace(
            "gg | (pg & carry[L])", "pg ? carry[L] : gg"
        )
    a = s.index("            reg [", s.index("begin : chunk1"))
    b = s.index("    end else begin : original_widths", a)
    mid = n // 2 + split
    p = f"chunk0.r1[{cut}]"
    high = f"r2[{n}:{mid}] + cross_carry"
    out = f"""            reg [{n}:0] r1, r2, r3;
            reg cross_carry;
            wire [{mid}:0] bottom = r1[{mid-1}:0] + {p};
            wire [{n-mid}:0] top = {high};
            always @(posedge clk) begin
                r1 <= sum;
                r2 <= {{r1[{n}:{mid}], bottom[{mid-1}:0]}};
                cross_carry <= {p+' & (&r1['+str(mid-1)+':0])' if look else 'bottom['+str(mid)+']'};
                r3 <= {{top, r2[{mid-1}:0]}};
            end
            assign final_sum[64:{cut}] = r3;
        end
"""
    return s[:a] + out + s[b:]


def generate():
    pool = list(
        product([30, 31, 32, 33, 34, 35, 36], range(3, 7), range(4), range(4), [-1, 0, 1], [0, 1])
    )
    for k in Random(22).sample(pool, 158):
        yield k, build(*k)
