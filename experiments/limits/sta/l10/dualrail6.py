"""Complement adjacent occupancy bits and choose the read polarity per pair."""

from run10 import parent
from random import Random

CASE = 6
HYPOTHESIS = "深度阈值寄存器交替取反，并让相邻数据对分别选择与或或或与，减少读端反相器。"
GUARD = "只改变状态编码，保留逻辑 levels 供关系证明。复位时 FULL 保持，非读出拍依然输出 X。"
WIN = "状态极性和读端选择的极性需要配合变化，按相邻位联合搜索。"
MISS = "相邻阈值的写控制也会变慢，下一步尝试去除首槽的写使能译码。"


def build(pol, mask, rev, group, form, cut):
    s = parent(6)
    s = s.replace("levels = state;", f"levels = state ^ 3'd{pol};").replace(
        "state <= {3{~Rst}} & {hi,middle,lo};",
        f"state <= ({{3{{~Rst}}}} & {{hi,middle,lo}}) ^ 3'd{pol};",
    )
    a, b = s.index("    (* keep *) wire rd1"), s.index("    assign dataOut")
    d = ["EMPTY", "(levels[0] & ~levels[1])", "(levels[1] & ~levels[2])", "levels[2]"]
    body = ""
    for i in [1, 2]:
        n = "~" if rev >> i & 1 else ""
        k = "(* keep *) " if mask >> i & 1 else ""
        body += f"    {k}wire rd{i} = {n}{d[i]};\n"
        d[i] = n + f"rd{i}"
    order = [[0, 1, 2, 3], [0, 2, 1, 3], [0, 3, 1, 2]][group]
    terms = []
    for j in range(2):
        pos = form >> j & 1
        ng = cut >> (2 + j) & 1
        items = []
        for i in order[2 * j : 2 * j + 2]:
            slot = f"slot{i}" if pos == (cut & 1) else f"~slot{i}"
            value = f"~({d[i]})" if pos else d[i]
            join = "|" if pos else "&"
            term = f"({{4{{{value}}}}} {join} {slot})"
            if pos != (cut & 1):
                term = f"~{term}"
            items.append(term)
        op = " & " if cut & 1 else " | "
        k = "(* keep *) " if mask >> (j + 3) & 1 else ""
        n = "~" if ng else ""
        body += f"    {k}wire [3:0] part{j} = {n}({op.join(items)});\n"
        terms.append(n + f"part{j}")
    body += f"    wire [3:0] word = {op.join(terms)};\n"
    return s[:a] + body + s[b:]


def generate():
    rng = Random(1006)
    for pol in [0, 2, 5, 7]:
        for form in range(4):
            for pos in range(2):
                for group in range(3):
                    p = (pol, 6, 4 if pol == 5 else 2, group, form, 12 + pos)
                    yield p, build(*p)
    for _ in range(240):
        p = (
            rng.choice([0, 2, 5, 5, 0, rng.randrange(8)]),
            rng.choice([6, 30, 6, 0, 14, 22]),
            rng.randrange(4) * 2,
            rng.randrange(3),
            rng.randrange(4),
            rng.randrange(4) * 4 | rng.randrange(2),
        )
        yield p, build(*p)
