"""Use a strict upper compare to qualify a non-strict subtraction result."""

from itertools import product
from run14 import parent

CASE = 4
OBSERVED = "严格比较需合并溢出位。68 份里最优仍多 5.320 µm² 和 44 ps，高段提前选通仅在迭代除法器胜出。"
HYPOTHESIS = (
    "严格比较下，若只有低段决定试减，高段相等且低段无借位。高段差值可由额外溢出位或高段严格大于选通。"
)
GUARD = "第九位为一时必须无条件试减。全宽相等时不能选择差值，低段差值也不能提前关断。保留逐级截断和除零掩码。"
WIN = "用高段比较提前放行高段差，保留完整比较控制原值。"
MISS = "有额外溢出位时，提前选通要额外合并一次判断。用较短的试减选择路径。"


def build(bits, stages, form, keep):
    s = parent(4)
    for j in range(9):
        if not (stages >> j & 1):
            continue
        flag = f"rem[{j+1}][7] | gh"
        attr = "(* keep *) "
        early = attr if keep & 1 else ""
        take = "" if keep & 2 else attr
        original = f"        (* keep *) wire take = {flag} | (ph & low);"
        assert s.count(original) == 1
        s = s.replace(
            original,
            f"        {early}wire early = {flag};\n        {take}wire take = early | (ph & low);",
        )
        lines = []
        for i in range(8):
            r, d = f"x[{i}]", f"delta[{i}]"
            expr = f"{r} ^ (take & {d})"
            if bits >> i & 1:
                expr = [
                    f"(early & ({r} ^ {d})) | (~take & {r})",
                    f"({r} ^ (early & {d})) & (~take | early)",
                    f"early ? ({r} ^ {d}) : (~take & {r})",
                ][form]
            lines.append(f"        assign rem[{j}][{i}] = {expr};")
        s = s.replace(f"        assign rem[{j}] = x ^ ({{8{{take}}}} & delta);", "\n".join(lines))
    return s


def generate():
    for m, stages, k in product(range(1, 8), [511, 256, 255, 1], [0, 1]):
        p = (m << 5, stages, 0, k)
        yield p, build(*p)
    for st, f, k in product([511, 510, 256], [1, 2], [0, 2]):
        p = (224, st, f, k)
        yield p, build(*p)
