"""Change the bypass and comparator group boundaries independently."""

from random import Random
from mixcmp3 import build as compare

CASE = 3
HYPOTHESIS = "只在少数进位边界改变前缀跨度，降低比较器和幅值数据在同一位上的负载。"
GUARD = "旁路的条件为整段传播，首段和尾段仍需逐位处理。"
WIN = "在高分跨度上复测端点连接和两条流程的延时。"
MISS = "不再扩大分组搜索，转向控制或符号路径的结构变化。"


def build(steps, cut, low, high, ctrl, mode):
    s = compare(cut, low, 0, 0, high, ctrl, mode, 1)
    a = s.index("        if (i >= 3")
    b = s.index("            assign chain[0]", a)
    end = steps[0]
    groups = {}
    for w in steps[1:]:
        end += w
        groups.setdefault(w, []).append(end)
    cond = {w: " || ".join(f"(i+1 == {n})" for n in ends) for w, ends in groups.items()}
    active = " || ".join(cond.values())
    span = "".join(f"({v}) ? {w} : " for w, v in cond.items()) + "1"
    s = s[:a] + f"""        if ({active}) begin : block
            localparam W = {span};
            localparam L = i+1-W, H = i;
            wire [W:0] chain;
""" + s[b:]
    return s.replace("j<4;", "j<W;").replace("t = chain[4];", "t = chain[W];")


def generate():
    r = Random(945)
    for _ in range(350):
        steps = [3] + [4] * 6
        for j in r.sample(range(7), r.choice([1, 1, 2, 2, 3])):
            steps[j] += r.choice([-1, 1])
        k = (
            steps,
            r.choice([13, 14, 14, 14, 15, 16]),
            r.choice([12, 12, 12, 10, 8, 4]),
            r.choice([4, 4, 4, 0, 8]),
            r.choice([0, 0, 0, 1]),
            r.choice([1, 3, 4, 4, 4]),
        )
        yield k, build(*k)
