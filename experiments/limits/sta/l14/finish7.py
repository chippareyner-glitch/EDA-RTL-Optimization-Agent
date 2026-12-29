"""Close complete low blocks before the second pipeline register."""

from run14 import parent
from itertools import product
from random import Random

CASE = 7
OBSERVED = "仅将第 8 到 15 位提前一拍完成修正，省下一个进位寄存器。分界在低四位。"
HYPOTHESIS = "对先得到块间进位的分块提前完成全部修正，让第二级边界不再保存单独的加一标志。"
GUARD = "每块输出低八位。跨块进位仍由第一级未修正的和及传播标志生成，所有输出位经过同样的流水拍数。"
WIN = "根据综合时序挑出可在第二级封闭的分块，去掉无后继的修正标志。"
MISS = "一次完成八位修正会拖慢第二级，分级处理仍有必要。"


def build(mask, split, mode, attr, flags):
    s = parent(7)
    for j in range(1, 6):
        if not mask >> (j - 1) & 1:
            continue
        a = s.index("            // Apply 1", s.index(f"begin : chunk{j}"))
        b = s.index("            assign last_sum", a)
        k = lambda i: "(* keep *) " if attr >> i & 1 else ""
        body = f"            wire cin = chunk{j-1}.cout;\n"
        if not split:
            body += "            wire [7:0] fixed_sum = r1[7:0] + cin;\n"
        else:
            body += f"""            wire [7:0] fixed_sum;
            {k(0)}wire pass_low = &r1[{split-1}:0];
            {k(1)}wire inc_hi = cin & pass_low;
"""
            for i in range(8):
                lo = split if i >= split else 0
                seed = "inc_hi" if lo else "cin"
                if i > lo:
                    if mode == 1 and i > split:
                        seed = f"cin & (&r1[{i-1}:0])"
                    elif mode == 2 and i > split:
                        seed = f"inc{i-1} & r1[{i-1}]"
                    else:
                        seed += f" & (&r1[{i-1}:{lo}])"
                body += f"            wire inc{i} = {seed};\n"
                body += f"            assign fixed_sum[{i}] = r1[{i}] ^ inc{i};\n"
        body += """            always @(posedge clk) begin
                r1 <= sum;
                r2 <= fixed_sum;
                r3 <= r2;
            end
"""
        s = s[:a] + body + s[b:]
        if j < 5 and flags >> (j - 1) & 1:
            a = s.index("            reg propagate;", s.index(f"begin : chunk{j}"))
            b = s.index("\n", s.index("propagate <= &p;", a))
            s = s[:a] + "            wire propagate = &r1[7:0];" + s[b:]
    return s


def generate():
    for m, d in product([1, 2, 3, 4, 7, 15, 31], range(7)):
        for a in ([0] if d == 0 else [0, 3]):
            p = [m, d, 0, a, 0]
            yield p, build(*p)
    r = Random(147)
    for _ in range(139):
        m = r.choice([1, 1, 2, 3, 3, 4, 5, 7, 9, 15, 31])
        p = [
            m,
            r.randrange(2, 7),
            r.randrange(3),
            r.randrange(4),
            r.choice([0, 0, r.randrange(1, 16)]) & m,
        ]
        yield p, build(*p)
