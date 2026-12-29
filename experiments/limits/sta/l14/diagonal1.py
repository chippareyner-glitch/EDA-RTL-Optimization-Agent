"""Use complementary diagonal conditions in the lower and truncated upper rows."""

from run14 import parent
from itertools import product
from random import Random

CASE = 1
OBSERVED = "上下半区同时改用禁用条件，最佳只追平。应检查映射后的实际门型。"
HYPOTHESIS = "低两位控制恰有一位有效时，低半区的两个非对角输入可以用禁用条件选择。在末两行同时改用禁用条件，减少相反极性共存。"
GUARD = "低半区仅在两个控制不同且高位无效时选择该组，高位溢出一律补零。逐份穷举 2048 组输入。"
WIN = "把每条译码的所有消费者一起换极性，复查两个流程是否都消除了重复译码。"
MISS = "对角异或与新极性仍需额外逻辑，保持四行的原译码。"


def build(hit, rail, upper, keep, order):
    s = parent(1)
    k = lambda i: "(* keep *) " if keep >> i & 1 else ""
    h = ["ctrl[0] ^ ctrl[1]", "n0 & n3", "d1 | d2", "~(d0 | d3)"][hit]
    s = s.replace("    wire l0", f"    {k(0)}wire middle = {h};\n    wire l0")
    for j in (1, 2):
        a = f"ctrl[{j-1}]"
        b = f"ctrl[{2-j}]"
        expr = [f"~d{j}", f"~({a} & ~{b})", f"{b} | d0", f"d3 | ~{a}"][(rail >> (2 * j - 2)) & 3]
        s = s.replace(f"wire n{j} = ~d{j};", k(j) + f"wire n{j} = {expr};")
    for i in range(4):
        a = s.index(f"    wire l{i}")
        b = s.index(";", a)
        clauses = [f"(n{j} | in[{i+j}])" for j in (2, 1)]
        if order & 1:
            clauses.reverse()
        clauses.insert(0 if order & 2 else 2, "middle")
        s = s[:a] + f"    {k(3)}wire l{i} = ~({' & '.join(clauses)})" + s[b:]
    if upper & 1:
        s = s.replace("(d0 & in[6]) | (d1 & in[7])", "~ctrl[1] & (n0 | in[6]) & (n1 | in[7])")
    if upper & 2:
        s = s.replace("n3 & (ctrl[0] | pair) & (n1 | in[6])", "(~ctrl[0] & pair) | (d1 & in[6])")
    for j in range(3):
        s = s.replace(f"wire z{j} =", k(4 + j) + f"wire z{j} =")
    return s


def generate():
    for p in product([0, 1], [0, 5, 10, 15], range(4), [0, 1, 6, 7, 8, 14, 15, 127], [0]):
        yield p, build(*p)
    r = Random(141)
    for _ in range(139):
        p = [r.randrange(i) for i in [4, 16, 4, 128, 4]]
        yield p, build(*p)
