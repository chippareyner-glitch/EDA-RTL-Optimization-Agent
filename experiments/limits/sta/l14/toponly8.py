"""Use the last three-bit generate, rather than the six-bit generate, for the top difference."""

from fork8 import build as fork
from itertools import product
from random import Random

CASE = 8
OBSERVED = "最佳样本没有启用三位提前选择，收益来自显式保留高三位的阻断信号。"
HYPOTHESIS = "高段已拆成两组三位。在第 5 位以上，试减成功而最高三位未自行生成进位时，这三位的差同样为零，末两位可更早选择。"
GUARD = "最高三位的生成项只可替代差值臂使能，原值臂仍须用完整进位。最高位成功必零另需余数界，不能直接推广到其他除法器。"
WIN = "将高段全零的条件递归到更短的后缀，逐条控制写回，避免共享一路晚到信号。"
MISS = "最高三位的提前使能会增加该生成项的负载，第六差位仍受局部进位约束。"


def build(base, where, sel, keep, cin, mask):
    s = fork(*[[1, 8, 20, 7, 5], [2, 0, 20, 7, 3], [1, 0, 16, 7, 0]][base])
    if where & 1:
        s = s.replace("stay & gh & sub[6]", "stay & top_g & sub[6]")
    if where & 2:
        s = s.replace("after7 & gh", "after7 & top_g")
    if sel:
        val = [
            "",
            "(top_g & sub[5]) | (~CO & r[5])",
            "top_g ? sub[5] : (~CO & r[5])",
            "(gh & sub[5]) | (~CO & r[5])",
            "CO ? sub[5] : r[5]",
        ][sel]
        a = s.index("    assign next_r[5] = ")
        s = s[:a] + f"    assign next_r[5] = {val}" + s[s.index(";", a) :]
    if cin:
        a = s.index("            assign carry[t+1] =", s.index("begin : shortcut"))
        t = ["", "mid_g | (~kill1 & gl)", "(mid_g | gl) & (mid_g | ~kill1)"][cin]
        s = s[:a] + "            assign carry[t+1] = " + t + s[s.index(";", a) :]
    for j, key in enumerate(("top_g", "gh", "kill0", "mid_g", "kill1", "ph")):
        if keep >> j & 1:
            t = f"wire {key} ="
            s = (
                s.replace("(* keep *) " + t, t)
                if "(* keep *) " + t in s
                else s.replace(t, "(* keep *) " + t)
            )
    if mask:
        s = s.replace("MAJORITY = 8'd7;", "MAJORITY = 8'd" + str(mask) + ";")
    return s


def generate():
    for p in product([0, 1], range(4), range(5), [0, 1, 4], [0, 1], [0]):
        yield p, build(*p)
    r = Random(14817)
    for _ in range(131):
        p = [
            r.choice([0, 0, 1, 2]),
            r.randrange(4),
            r.randrange(5),
            r.choice([0, 0, 0, 1 << r.randrange(6)]),
            r.randrange(3),
            r.choice([3, 7, 15, 35, 39, 47]),
        ]
        yield p, build(*p)
