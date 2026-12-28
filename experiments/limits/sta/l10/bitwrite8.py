"""Use different select implementations for early and late remainder bits."""

from random import Random
from tailbound8 import build as tail, GUARD

CASE = 8
HYPOTHESIS = "各位差值到达时间不同，复用同一个 CO，分别测试按位与或、或与和门控异或。"
WIN = "只调整写回端落后位的选择器，确认未引入新的全局关键路径。"
MISS = "逐位选用门型未优于全宽统一写回，保留统一形式。"


def build(mask, form, carry, top, guard):
    s = tail(carry, top, guard, 3, 39, 1)
    a = s.index("    assign next_r[6:0]")
    b = s.index("    assign next_r[7]")
    body = ""
    for i in range(7):
        r, d, f = f"r[{i}]", f"delta[{i}]", f"sub[{i}]"
        expr = [
            f"({f} | ~CO) & ({r} | CO)",
            f"({f} & CO) | ({r} & ~CO)",
            f"{r} ^ (CO & {d})",
            f"CO ? {f} : {r}",
        ][form if mask >> i & 1 else 0]
        body += f"    assign next_r[{i}] = {expr};\n"
    return s[:a] + body + s[b:]


def generate():
    for mask in range(128):
        p = (mask, 2, 3, 200, 2)
        yield p, build(*p)
    r = Random(148)
    for _ in range(136):
        p = (
            r.randrange(128),
            r.choice([1, 3]),
            r.choice([3, 3, 3, 7, 15, 31, r.randrange(64) | 3]),
            r.choice([200, 200, 128, 208]),
            r.choice([0, 1, 2, 2, 2, 3, 6, 7]),
        )
        yield p, build(*p)
