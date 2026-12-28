"""Factor the two group carries into independently chosen sum or product forms."""

from random import Random
from run11 import parent

CASE = 5
HYPOTHESIS = "将试减旁路的或与形式用到累加器，分别展开第 5 位与最高进位的选择条件。"
GUARD = "只有在活动拍才能产生进位。非活动拍的生成项必须为零，原始传播项只能与已门控的进位组合。"
WIN = "分别选用两种分组进位等价式，并按新的扇出重新衡量顶位。"
MISS = "累加器还受两路输入使能限制，旁路形式不足以单独改善评分。"


def build(code, keep, pol, source, late):
    s = parent(5)
    for j, (i, seed, lo) in enumerate([(5, 2, 2), (8, 6, 6)]):
        g, p = f"gen{i}", f"pass{i}"
        v = f"c[{seed}]"
        target = f"{g} | ({p} & {v})"
        kind = (code >> (2 * j)) & 3
        expr = [
            target,
            f"({p} | {g}) & ({v} | {g})",
            f"({g} | {v}) & ({g} | {p})",
            f"({v} & {p}) | {g}",
        ][kind]
        assert target in s
        s = s.replace(target, expr)
        sel = "raw_p" if source >> j & 1 else "p"
        a = s.index(f"wire {p} = ") + len(f"wire {p} = ")
        s = s[:a] + f"&{sel}[{i-1}:{lo}]" + s[s.index(";", a) :]
        for m, key in enumerate((g, p)):
            tag = f"(* keep *) wire {key} = "
            attr = "(* keep *) " if keep >> (2 * j + m) & 1 else ""
            a = s.index(tag)
            b = s.index(";", a)
            rhs = s[a + len(tag) : b]
            if pol >> (2 * j + m) & 1:
                s = s[:a] + f"{attr}wire n{key} = ~({rhs});\n    wire {key} = ~n{key}" + s[b:]
            else:
                s = s[:a] + attr + f"wire {key} = " + s[a + len(tag) :]
    if late & 1:
        s = s.replace("p[5] & c[5]", "raw_p[5] & c[5]")
    if late & 2:
        s = s.replace("p[7] & (g[7] | g[6])", "raw_p[7] & (g[7] | g[6])")
    if late & 4:
        s = s.replace("raw_p[6] & c[6]", "p[6] & c[6]")
    return s


def generate():
    for code in range(16):
        for pol in [0, 1, 2, 4, 8, 10, 15]:
            p = (code, 15, pol, 1, 0)
            yield p, build(*p)
    r = Random(115)
    for _ in range(201):
        p = (
            r.randrange(16),
            r.choice([15, 15, 15, r.randrange(16)]),
            r.choice([0, 0, r.randrange(16)]),
            r.choice([1, 1, r.randrange(4)]),
            r.choice([0, 0, 0, r.randrange(8)]),
        )
        yield p, build(*p)
