"""Replace only the late zero-test leaves by their one-bit predictions."""

from random import Random
from run11 import parent

CASE = 3
HYPOTHESIS = "符号的归零树在两个流程分别等待第 22、28 位。只替换少量迟到叶子，其他位直接复用已有幅值。"
GUARD = "只在异号模加下预测。若有非零低位已经决定非零；若低位全零则上一位或值就是本位进位。"
WIN = "在两份最长路径的并集上稀疏预测，不必复制整个高位段。"
MISS = "稀疏预测后归约树重新排列，继续试无额外异或的分层归约。"


def build(mask, style, src, keep, split):
    s = parent(3)
    term = ["(A | B)", "(x | B)", "(x | A)", "(p | B)"][style]
    k = lambda i: "(* keep *) " if keep >> i & 1 else ""
    at = s.index("    wire keep_sign =")
    end = s.index("    assign c =", at)
    body = f"""    // At the lowest nonzero bit all preceding sum bits are zero,
    // so the preceding A | B predicts this bit's incoming carry.
    localparam [30:0] PREDICT = 31'h{mask:08x};
    wire [M-1:0] diff = {"p" if src else "x"} ^ ({term} << 1);
    wire [M-1:0] test_bit;
    for (i=0; i<M; i=i+1) begin : zero_test
        assign test_bit[i] = PREDICT[i % 31] ? diff[i] : mag[i];
    end
"""
    if split:
        body += f"""    localparam CUT = M>{split} ? M-{split} : 1;
    {k(0)}wire lower = |(test_bit << (M-CUT));
    {k(1)}wire upper = |(test_bit >> CUT);
    wire keep_sign = same | lower | upper;
"""
    else:
        body += "    wire keep_sign = same | (|test_bit);\n"
    return s[:at] + body + s[end:]


def generate():
    r = Random(1103)
    for i in range(12, 31):
        for v in [(1 << i), (1 << i) | (1 << 22) | (1 << 28)]:
            for mode in range(3):
                k = (v, mode, 0, 0, 0)
                yield k, build(*k)
    for _ in range(190):
        m = sum(1 << i for i in r.sample(range(15, 31), r.randint(1, 5)))
        k = (
            m | r.choice([0, 1 << 22, 1 << 28, 1 << 22 | 1 << 28]),
            r.randrange(4),
            r.randrange(2),
            r.randrange(4),
            r.choice([0, 0, 0, 3, 5, 9, 12]),
        )
        yield k, build(*k)
