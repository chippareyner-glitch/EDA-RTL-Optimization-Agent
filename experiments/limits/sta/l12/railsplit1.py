"""Use independent but equivalent select and disable terms for the boundary column."""

from random import Random
from run12 import parent

CASE = 1
HYPOTHESIS = "对角译码从零移位条件派生。高位或与选择单独生成禁用条件，减少低位译码到读出的反相路径。"
GUARD = "正反两套条件在四种低位控制下必须互补，全部 2048 个二值输入逐一核对。"
WIN = "分别合成低位正极性与上界负极性译码，实测收益高于共享反相器。"
MISS = "综合器重新合并了等价译码，独立选择禁用条件没有提分。"


def build(positive, negative, zero, hold, order, mux):
    s = parent(1)

    def attr(name):
        return "(* keep *) " if hold >> name & 1 else ""

    out = ""
    for j in [0, 3, 1, 2]:
        t = f"ctrl[{int(j==2)}]"
        o = f"ctrl[{int(j!=2)}]"
        if j == 0:
            d = "~(ctrl[0] | ctrl[1])"
            n = ["~d0", "ctrl[0] | ctrl[1]", "~(~ctrl[0] & ~ctrl[1])"][zero]
        elif j == 3:
            d = "ctrl[0] & ctrl[1]"
            n = "~d3"
        else:
            d = [
                f"~({o} | d0)",
                f"~(~{t} | {o})",
                f"({t} & n3)",
                f"({t} & ~{o})",
                f"({t} & ({o} ^ {t}))",
            ][positive[j - 1]]
            n = [f"~d{j}", f"~({t} & ~{o})", f"({o} | d0)", f"(~{t} | {o})", f"(d3 | ~{t})"][
                negative[j - 1]
            ]
        out += f"    {attr(j)}wire d{j} = {d};\n    {attr(j+4)}wire n{j} = {n};\n"
    s = s[: s.index("    wire d0")] + out + s[s.index("    wire l0") :]
    if order:
        for i in range(4):
            old = f"(in[{i+2}] & d2) | (in[{i+1}] & d1)"
            if order >> i & 1:
                s = s.replace(old, f"(in[{i+1}] & d1) | (in[{i+2}] & d2)")
    if mux & 1:
        s = s.replace("n3 & (ctrl[0] | pair) & (n1 | in[6])", "(~ctrl[0] & pair) | (d1 & in[6])")
    if mux & 2:
        s = s.replace("(ctrl[1] & in[7]) | (~ctrl[1] & in[5])", "ctrl[1] ? in[7] : in[5]")
    return s


def generate():
    for pos in [[0, 0], [1, 0], [0, 1], [0, 3], [1, 1]]:
        for n in range(5):
            for h in [0, 1, 7, 17, 21, 65, 85]:
                p = (pos, [0, n], 1, h, 0, 0)
                yield p, build(*p)
    r = Random(1201)
    for _ in range(154):
        p = (
            [r.randrange(5), r.randrange(5)],
            [r.randrange(5), r.randrange(5)],
            r.randrange(3),
            r.randrange(256),
            r.randrange(16),
            r.randrange(4),
        )
        yield p, build(*p)
