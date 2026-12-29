"""Choose the speculative carry seed of each block independently."""

from run14 import parent
from random import Random

CASE = 3
OBSERVED = "四位进位旁路分别用常量作初值，省下 0.532 µm²，但延时增加 23.5 ps。"
HYPOTHESIS = (
    "每个四位旁路可按极性独立选常零、常一或首位 B 作为局部进位。只有全传播时才需要区分三种结果。"
)
GUARD = "常零用或合并，常一用与合并，首位作种子时必须完整选择。比较、模加的零符号与参数界限保持不变。"
WIN = "让长链上的相邻组合门按位交替反相，再检查归零路径的重新平衡。"
MISS = "常量种子需要计算首位真实生成项，抵消了简化末端选择器的收益。"


def build(zeros, ones, free, hold):
    s = parent(3)
    s = s.replace(
        "            assign chain[0] = B[L];",
        f"""            localparam [5:0] ZERO = 6'd{zeros}, ONE = 6'd{ones};
            localparam [5:0] FREE = 6'd{free}, HOLD = 6'd{hold};
            localparam J = ((i-6)/4)%6;
            assign chain[0] = ZERO[J] ? 1'b0 : ONE[J] ? 1'b1 : B[L];""",
    )
    a = s.index("            (* keep *) wire pass")
    b = s.index("            assign k[i+1]", a)
    s = s[:a] + """            wire pass = &p[H:L];
            wire t = chain[4];
            if (!FREE[J]) begin : use_pass
                (* keep *) wire pass_term = pass;
            end
            if (HOLD[J]) begin : use_local
                (* keep *) wire local_term = t;
            end
            wire next_k = ZERO[J] ? (t | (pass & k[L])) :
                          ONE[J] ? (t & (~pass | k[L])) :
                          pass ? k[L] : t;
""" + s[b:]
    return s


def generate():
    for m in range(1, 64):
        for z, o in [(m, 0), (0, m), (m & 21, m & 42)]:
            yield [z, o, 0, 0], build(z, o, 0, 0)
    r = Random(143)
    for _ in range(126):
        z = r.randrange(64)
        p = [z, r.randrange(64) & ~z, r.choice([0, r.randrange(64)]), r.choice([0, r.randrange(64)])]
        yield p, build(*p)
