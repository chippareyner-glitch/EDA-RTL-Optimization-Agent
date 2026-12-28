"""Retiming low-bit corrections into stage two, with no new pipeline boundaries."""

from random import Random
from run10 import parent

CASE = 7
HYPOTHESIS = "低编号块较早得到块间进位，利用第二级空闲时间完成低位修正，第三级只需加一到余下高位。"
GUARD = "通过寄存边界的仍是一份部分和与一位进位，末块另传原始最高位。输出拍、间断使能与异步复位保持原时序。"
WIN = "按进位抵达时刻切分修正，每块的分界取决于前级进位链长度。"
MISS = "第二级的进位余量有限，过早修正会把路径转移到同一寄存器边界。"


def build(widths, hold, mode):
    s = parent(7)
    for j, w in enumerate(widths, 1):
        if not w:
            continue
        a = s.index("            reg cin;", s.index(f"begin : chunk{j}"))
        b = s.index("            always @(posedge clk) begin", a)
        high = 8 if j == 7 else 7
        c = f"chunk{j-1}.cout"
        attr = lambda i: "(* keep *) " if hold >> i & 1 else ""
        body = f"""            // Apply {w} low correction bits before the second register.
            reg cin;
            {attr(0)}wire pass_low = &r1[{w-1}:0];
            always @(posedge clk) cin <= {c} & pass_low;
            wire [8:0] corrected;
            wire [{w-1}:0] low_fix;
"""
        for i in range(w):
            seed = c if not i else f"({c} & (&r1[{i-1}:0]))"
            body += f"            assign low_fix[{i}] = r1[{i}] ^ {seed};\n"
        body += f"            assign corrected[{w-1}:0] = r2[{w-1}:0];\n"
        for i in range(w, high + 1):
            v = "cin" if i == w else f"cin & (&r2[{i-1}:{w}])"
            if mode and i > w and i - w >= mode:
                v = f"inc{w+mode-1} & (&r2[{i-1}:{w+mode-1}])"
            k = attr(1) if i == w + mode - 1 else ""
            op = "|" if i == 8 else "^"
            body += f"            {k}wire inc{i} = {v};\n            assign corrected[{i}] = r2[{i}] {op} inc{i};\n"
        s = (
            s[:a]
            + body
            + s[b:].replace(f"r2 <= r1[{high}:0];", f"r2 <= {{r1[{high}:{w}],low_fix}};", 1)
        )
    return s


def generate():
    r = Random(107)
    for j in [1, 2, 3, 4, 5, 6, 7]:
        for i in range(1, 7):
            p = ([i] * j + [0] * (7 - j), 0, 0)
            yield p, build(*p)
    for _ in range(96):
        w = sorted([r.choice([0, 0, 1, 2, 3, 4, 5, 6]) for _ in range(7)], reverse=True)
        p = (w, r.randrange(4), r.choice([0, 0, 2, 3, 4]))
        yield p, build(*p)
