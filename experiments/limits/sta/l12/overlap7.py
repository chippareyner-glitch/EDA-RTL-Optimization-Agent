"""Move one prefix endpoint or share the prefix at two endpoints in each chunk."""

from itertools import product
from run12 import parent

CASE = 7
HYPOTHESIS = "第 6 位和处于两条最长路径，尝试在第 5 和第 6 位之间共用局部前缀。"
GUARD = "分块、流水级、有效位、复位和分块间修正均保持不变。OR 传播只用于与生成项相或的单步进位。"
WIN = "先从两条流程的共同终点倒推，再和逐位进位表达联调。"
MISS = "关键位前移旁路或多设终点都未换来净收益，需要同时看另一段的到达时间。"


def build(start, mask, g, alt, hold, kind):
    s = parent(7)
    s = (
        s.replace(
            "if (i == 6)",
            f"""localparam [7:0] CUT = 8'h{mask:02x};
                if (CUT[i])""",
        )
        .replace("L = i+1-3;", f"L = {start}, W = i+1-L;")
        .replace("[3:0] c;", "[W:0] c;")
        .replace("t<3;t=t+1", "t<W;t=t+1")
        .replace("gg = c[3]", "gg = c[W]")
    )
    s = s.replace("8'h6e", f"8'h{g:02x}")
    if alt:
        s = s.replace(
            "if (USE_G[i])",
            f"""localparam [7:0] USE_OR = 8'h{alt:02x};
                    if (USE_OR[i]) assign carry[i+1] = g[i] | ((x[i] | y[i]) & carry[i]);
                    else if (USE_G[i])""",
        )
    for k, sig in enumerate(["gg", "pg"]):
        if not (hold >> k & 1):
            s = s.replace("(* keep *) wire " + sig + " =", "wire " + sig + " =")
    if kind & 1:
        s = s.replace("pg ? carry[L] : gg", "gg | (pg & carry[L])")
    if kind & 2:
        s = s.replace("p[L+t] ? c[t] : y[L+t]", "g[L+t] | (p[L+t] & c[t])")
    return s


def generate():
    for g in range(0, 256, 2):
        if not g & 64:
            p = [4, 64, g, 0, 3, 0]
            yield p, build(*p)
    for start, mask, kind, hold in product((2, 3, 4), (32, 64, 96, 192, 112), range(4), (0, 3)):
        if mask == 112 and start == 4:
            continue
        if (start, mask, kind, hold) == (4, 64, 0, 3):
            continue
        p = [start, mask, 46, 0, hold, kind]
        yield p, build(*p)
    for mask in (32, 64, 96):
        for a in range(2, 64, 2):
            if a & mask:
                continue
            p = [4, mask, 110, a, 3, 0]
            yield p, build(*p)
