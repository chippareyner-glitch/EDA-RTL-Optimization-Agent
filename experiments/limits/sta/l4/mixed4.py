"""Vary comparison and subtract carry partitions independently in nine divider stages."""

from div_low import build as split
from functools import lru_cache
from random import Random

CASE = 4


@lru_cache(None)
def block(i, w, comp, upper, form, hold):
    s = split(w, comp, upper, hold)
    a = s.index(f"    begin : stage{i}")
    b = s.index("    end\n", s.index(f"assign rem[{i}] = ", a))
    stage = s[a : b + 8]
    if form == 1:
        stage = (
            stage.replace("bn[i] ^ c[i]", "neg_b[i] ^ c[i]")
            .replace("delta[i] ? x[i] : bn[i]", "delta[i] ? x[i] : neg_b[i]")
            .replace("assign c[0] = 1'b1;", "assign c[0] = 1'b0;")
        )
    elif form == 2:
        stage = stage.replace("(x[i] ^ B[i]) ? x[i] : d[i]", "g[i] | (p[i] & d[i])")
    elif form == 3:
        stage = stage.replace(
            "delta[i] ? x[i] : bn[i]", f"i < {w} ? (delta[i] ? x[i] : bn[i]) : (g[i] | (p[i] & c[i]))"
        )
    elif form == 4:
        stage = stage.replace(
            "delta[i] ? x[i] : bn[i]", f"i >= {w} ? (delta[i] ? x[i] : bn[i]) : (g[i] | (p[i] & c[i]))"
        )
    return stage


def build(a, b, mask):
    s = split(5, 0, 0, 0)
    header = s[: s.index("    begin : stage8")]
    if a[3] == 1 or b[3] == 1:
        header = header.replace("    wire [7:0] bn", "    wire [7:0] neg_b = -B;\n    wire [7:0] bn")
    return (
        header
        + "\n".join(block(i, *(a if (mask >> i) & 1 else b)) for i in reversed(range(9)))
        + s[s.index("    endgenerate") :]
    )


def generate():
    r = Random(444)
    for _ in range(270):
        a = [r.choice([4, 5, 5, 6]), 0, r.choice([0, 0, 2]), 0, 0]
        b = [
            r.randrange(3, 8),
            r.choice([0, 0, 0, 1, 2]),
            r.choice([0, 0, 2, 3, 1]),
            r.choice([0, 0, 1, 2, 3, 4]),
            r.choice([0, 0, 0, 2]),
        ]
        mask = r.choice([0, 0, 1, 256, 257, 170, 341, 254, 510, 255, 238, 56, r.randint(1, 510)])
        k = (a, b, mask)
        yield k, build(*k)
