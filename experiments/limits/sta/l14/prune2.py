"""Remove the original reduction anchors after introducing the new high taps."""

from fences2 import build as boundaries, GUARD
from itertools import product
from random import Random

CASE = 2
OBSERVED = "取消第 8、15 位原传播保留点没有提分，保留三处高位进位及两处传播约束。"
HYPOTHESIS = "在 17 和 20 之间新增进位保留点后，先前第 8、15 位的全传播信号可能不再需要固定。逐一移除或换成反向归约。"
WIN = "遇到前缀共享时，同时检查原有的传播节点，去掉能被下游保留点替代的约束。"
MISS = "不能仅靠新增进位覆盖原有的全传播信号，保留原有两处归约。"


def build(h, earlier, upper, ctrl, form):
    s = boundaries(1179648 | h, 0, 0)
    for j, mode in ((8, earlier), (15, upper)):
        key = f"(* keep *) wire prop{j} = "
        if not mode:
            continue
        a = s.index(key)
        b = s.index(";", a)
        expr = s[a + len(key) : b]
        if mode == 1:
            expr = f"wire prop{j} = " + expr
        elif mode == 2:
            expr = f"(* keep *) wire stop{j} = ~({expr});\n        wire prop{j} = ~stop{j}"
        elif mode == 3:
            expr = f"wire prop{j} = &x[{j-1}:1]"
        else:
            expr = key + f"&x[{j-1}:1]"
        s = s[:a] + expr + s[b:]
    if ctrl & 1:
        s = s.replace("(* keep *) wire first =", "wire first =")
    if ctrl & 2:
        s = s.replace("wire shared =", "(* keep *) wire shared =")
    if ctrl & 4:
        s = s.replace("wire c15 =", "(* keep *) wire c15 =")
    if form:
        for i in range(16, 24):
            if form >> i & 1:
                s = s.replace(f"&{{x[{i-1}:15],c15}}", f"&{{first,prop15,x[{i-1}:15]}}")
    return s


def generate():
    for p in product([1 << 18, 1 << 19], range(3), range(5), [0, 1, 2, 4], [0, 1 << 17]):
        yield p, build(*p)
    r = Random(14212)
    for _ in range(176):
        p = [
            r.choice([1 << 18, 1 << 19]),
            r.choice([0, 0, 1, 2]),
            r.randrange(5),
            r.randrange(8),
            r.randrange(256) << 16,
        ]
        yield p, build(*p)
