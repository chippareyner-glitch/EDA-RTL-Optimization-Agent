"""A carry generated solely below bit two clears all high difference bits."""

from run14 import parent
from random import Random
from itertools import product

CASE = 8
OBSERVED = "只有 2 份超过上轮。若商位进位完全来自低两位，高六位的差必为零。"
HYPOTHESIS = (
    "试减成功而高段没有自行产生进位时，高六位必逐位互补，差的高六位全零。高位差数据可提前由 gh 开门。"
)
GUARD = "只在低两位以外使用。若全传播且无高段进位，每一位或值为一、与值为零，且低段进位为一。复位后的未知除数必须被隔离。"
WIN = "将末级选择拆成两个不对称条件，用差值在特定进位来源下恒零的性质消掉迟到选择。"
MISS = "高段自行进位的扇出与附加选择器抵消了绕开最终 CO 的收益。"


def build(mask, side, mode, hold):
    s = parent(8)
    for i in range(2, 6):
        if mask >> i & 1:
            a = s.index(f"    assign next_r[{i}] = ")
            b = s.index(";", a)
            g, f, h = f"sub[{i}]", f"r[{i}]", f"delta[{i}]"
            forms = [
                f"(gh & {g}) | (~CO & {f})",
                f"gh ? {g} : (~CO & {f})",
                f"CO ? (gh & {g}) : {f}",
                f"({f} ^ (gh & {h})) & (gh | ~CO)",
            ]
            s = (
                s[:a]
                + f"    assign next_r[{i}] = {forms[mode] if i==5 or mode<3 else forms[0]}"
                + s[b:]
            )
    if side & 1:
        s = s.replace("shift_one & sub[2]", "advance & gh & sub[2]")
    if side & 2:
        s = s.replace("tail_one & sub[6]", "stay & gh & sub[6]")
    if side & 4:
        s = s.replace("after7 & CO", "after7 & gh")
    for j, name in enumerate(("gl", "ph", "gh", "pass_mid", "before7")):
        if hold >> j & 1:
            s = s.replace(f"(* keep *) wire {name} =", f"wire {name} =")
    return s


def generate():
    for p in product(range(0, 64, 4), range(8), [0, 1], [0]):
        if p[:2] != (0, 0):
            yield p, build(*p)
    r = Random(1484)
    for _ in range(148):
        p = [
            r.randrange(16) * 4,
            r.randrange(8),
            r.randrange(4),
            r.choice([0, 1, 2, 4, 8, 16, r.randrange(32)]),
        ]
        yield p, build(*p)
