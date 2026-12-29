"""Move the second and third correction bytes ahead with a parallel high prefix."""

from quiesce7 import build as reset
from finish7 import GUARD
from itertools import product
from random import Random

CASE = 7
OBSERVED = "把更多修正块移到第二级，较上一版再省 3.192 µm²，但增加 25 ps。"
HYPOTHESIS = "第二个修正块的进位比首块更晚。将低半段与其余位提前归约，让晚进位只进入最后一级与门。"
WIN = "将前一块进位较晚的加一展开成两个部分积，复查相邻块的流水级余量。"
MISS = "分组后的修正仍受上一块进位和加一末位两条路径限制，保持原有第二块的分级修正。"


def build(mask, split, style, attr, inv):
    s = reset(4, 0, 15, 1)
    k = lambda n: "(* keep *) " if attr >> n & 1 else ""
    for j in (2, 3, 4):
        if not mask >> (j - 2) & 1:
            continue
        a = s.index("            // Apply 1", s.index(f"begin : chunk{j}"))
        b = s.index("            assign last_sum", a)
        body = f"""            {k(0)}wire cin = chunk{j-1}.cout;
            {k(1)}wire all_low = &r1[{split-1}:0];
            wire [7:0] fixed_sum;
"""
        for i in range(8):
            expr = "cin"
            if 0 < i <= split:
                expr = f"cin & (&r1[{i-1}:0])"
            if i > split:
                body += f"            {k(2)}wire pre{i} = &r1[{i-1}:{split}];\n"
                expr = [
                    f"cin & (all_low & pre{i})",
                    f"(cin & all_low) & pre{i}",
                    f"(cin & pre{i}) & all_low",
                    f"&{{all_low,pre{i},cin}}",
                    f"cin & (&r1[{i-1}:0])",
                ][style]
            body += f"            assign fixed_sum[{i}] = r1[{i}] ^ ({expr});\n"
        body += f"""            always @(posedge clk) begin
                r1 <= sum;
                r2 <= fixed_sum ^ 8'h{inv:02x};
                r3 <= r2 ^ 8'h{inv:02x};
            end
"""
        s = s[:a] + body + s[b:]
    return s


def generate():
    for p in product([1, 3], [3, 4], range(5), [0, 2, 3, 6, 7], [0]):
        yield p, build(*p)
    r = Random(1477)
    for _ in range(102):
        p = [
            r.choice([1, 1, 1, 2, 3, 7]),
            r.randrange(2, 6),
            r.randrange(5),
            r.randrange(8),
            r.choice([255, 128, 192, 240, 0]),
        ]
        yield p, build(*p)
