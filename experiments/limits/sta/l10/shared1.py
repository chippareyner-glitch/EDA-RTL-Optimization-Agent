"""Share the positive one-hot rails with the row that needs all four input choices."""

from random import Random
from itertools import permutations
from run10 import parent

CASE = 1
HYPOTHESIS = "高半区第一行复用低位译码的正极性，尝试去掉两条反向译码，混合移位可从零移位条件派生。"
GUARD = "对每份候选穷举 2048 组二值输入。高半区最后三行的越界项一律补零。"
WIN = "对译码的两个相反极性逐一统计扇出，小扇出项可通过改写单行消除。"
MISS = "同一组极性在不同映射下不能稳定节省译码，保留原来的共享二选一。"


def build(perm, style, ctrl, term, keep, reverse):
    s = parent(1)
    for j in [1, 2]:
        a, b = f"ctrl[{j-1}]", f"ctrl[{2-j}]"
        v = [f"~({b} | d0)", f"{a} & n3", f"{a} & ~{b}", f"~(~{a} | {b})", f"({a} ^ {b}) & {a}"][
            (ctrl // (5 ** (j - 1))) % 5
        ]
        start = s.index(f"wire d{j} = ") + len("wire d1 = ")
        s = s[:start] + v + s[s.index(";", start) :]
    pair = [
        "(ctrl[1] & in[7]) | (~ctrl[1] & in[5])",
        "ctrl[1] ? in[7] : in[5]",
        "(ctrl[1] | in[5]) & (~ctrl[1] | in[7])",
    ][style]
    a, b = s.index("    wire pair"), s.index("    assign out[4]")
    cells = [("d0", "in[4]"), ("d2", "in[6]"), ("ctrl[0]", "pair")]
    parts = []
    for i in perm:
        p, q = cells[i]
        if reverse >> i & 1:
            p, q = q, p
        parts.append(f"({p} & {q})")
    s = s[:a] + f"    wire pair = {pair};\n    wire z0 = ~({' | '.join(parts)});\n" + s[b:]
    old = "n3 & (ctrl[0] | pair) & (n1 | in[6])"
    s = s.replace(
        old,
        [
            old,
            "(~ctrl[0] & pair) | (d1 & in[6])",
            "(~ctrl[0] & pair) | (ctrl[0] & ~ctrl[1] & in[6])",
            "(ctrl[0] | pair) & (n1 | in[6]) & n3",
        ][term],
    )
    for i, name in enumerate(["d0", "d1", "d2", "pair", "z0", "z1", "d3"]):
        if keep >> i & 1:
            s = s.replace(f"    wire {name} =", f"    (* keep *) wire {name} =")
    return s


def generate():
    r = Random(101)
    seq = list(map(list, permutations(range(3))))
    for p in seq:
        for ctrl in [0, 12, 18, 3, 15]:
            for t in [0, 1]:
                for k in [0, 8, 31]:
                    v = (p, 0, ctrl, t, k, 0)
                    yield v, build(*v)
    for _ in range(247):
        v = (
            r.choice(seq),
            r.randrange(3),
            r.randrange(25),
            r.randrange(4),
            r.randrange(128),
            r.randrange(8),
        )
        yield v, build(*v)
