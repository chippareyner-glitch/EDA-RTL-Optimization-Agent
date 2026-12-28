"""Vary slot write polarity after regrouping the two middle reads."""

from random import Random
from itertools import product
from dualrail6 import build as dual, GUARD

CASE = 6
HYPOTHESIS = "首尾槽和中间槽分组以后，重新决定各槽的存储极性、写入门型和读端极性。"
WIN = "读端分组改变后再选存储和写入极性，不能沿用原来的最佳组合。"
MISS = "存储极性和写入形式无需改变，保留原写入路径。"


def build(modes, rev, hold, order):
    s = dual(0, 6, rev, 2, 2, hold)
    a = s.index("    reg [3:0]")
    b = s.index("    wire [3:0] slot0")
    regs = ["inverted"]
    aliases = ""
    for i, m in enumerate(modes, 1):
        slot = f"slot{i}"
        w = f"w{i}"
        inv = f"inv{i}"
        name = slot if m < 2 else inv
        regs.append(name)
        if m >= 2:
            aliases += f"    wire [3:0] {slot} = ~{inv};\n"
        src = "~dataIn" if m >= 2 else "dataIn"
        rhs = (
            f"{w} ? {src} : {name}"
            if m % 2 == 0
            else f"({{4{{{w}}}}} & {src}) | ({{4{{~{w}}}}} & {name})"
        )
        old = "inv" if i != 2 else "slot"
        j = s.index(f"        {old}{i} <= ")
        s = s[:j] + f"        {name} <= {rhs}" + s[s.index(";", j) :]
    s = s[:a] + "    reg [3:0] " + ", ".join(regs) + ";\n" + aliases + s[b:]
    if order & 1:
        s = s.replace(
            "({4{EMPTY}} & slot0) | ({4{levels[2]}} & slot3)",
            "({4{levels[2]}} & slot3) | ({4{EMPTY}} & slot0)",
        )
    if order & 2:
        s = s.replace("~part0 | ~part1", "~(part1 & part0)")
    return s


def generate():
    for modes in product(range(4), repeat=3):
        for rev in [0, 2, 6]:
            k = (list(modes), rev, 12, 0)
            yield k, build(*k)
    r = Random(116)
    for _ in range(110):
        k = (
            [r.choice([3, 3, 2, 0]), r.choice([0, 0, 1, 2, 3]), r.choice([3, 3, 2, 0])],
            r.choice([0, 2, 2, 6]),
            r.choice([0, 4, 8, 12]),
            r.randrange(4),
        )
        yield k, build(*k)
