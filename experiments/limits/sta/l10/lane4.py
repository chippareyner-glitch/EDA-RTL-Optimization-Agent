"""Transfer bitwise writeback to a strict, truncated combinational divider."""

from random import Random
from run10 import parent

CASE = 4
HYPOTHESIS = "把迭代除法的逐位选择经验单独迁移到九级组合除法，区分早晚到达的差值。"
GUARD = "严格比较和八位截断使余数上界不再成立。只改写逐位选择，保留所有差位、商位和除零行为。"
WIN = "保留可共享的选择器门型，分别验证首末两级。"
MISS = "组合除法每级增加的选择开销会重复九次，停止迁移这一门型。"


def build(bits, style, stage, swap):
    s = parent(4)
    for j in range(9):
        if not stage >> j & 1:
            continue
        old = f"        assign rem[{j}] = x ^ ({{8{{take}}}} & delta);"
        assert old in s
        result = []
        for i in range(8):
            x, d = f"x[{i}]", f"delta[{i}]"
            diff = f"({x} ^ {d})"
            expr = f"{x} ^ (take & {d})"
            if bits >> i & 1:
                expr = [
                    f"({diff} | ~take) & ({x} | take)",
                    f"({diff} & take) | ({x} & ~take)",
                    f"take ? {diff} : {x}",
                ][style]
            result.append(f"        assign rem[{j}][{i}] = {expr};")
        s = s.replace(old, "\n".join(result[::-1] if swap else result))
    return s


def generate():
    r = Random(154)
    for i in range(8):
        for j in range(i, 8):
            for st in range(3):
                p = (((1 << (j + 1)) - 1) ^ ((1 << i) - 1), st, 511, 0)
                yield p, build(*p)
    for _ in range(60):
        p = (
            r.choice([26, 229, 128, 64, 1, r.randrange(1, 256)]),
            r.randrange(3),
            r.choice([257, 510, 255, 511, r.randrange(1, 512)]),
            r.randrange(2),
        )
        yield p, build(*p)
