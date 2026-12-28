"""Share part of the group carry with the trial subtraction decision."""

from itertools import product
from random import Random
from cycle8 import build as cycle

CASE = 8
HYPOTHESIS = "试减差位与商位的两套并行进位存在交叠，尝试共用中间三位的生成与传播。"
GUARD = "保留低两位对未知除数的隔离。公共段的生成项假设输入为零，传播采用逐位或再连与。"
WIN = "差位与试减比较可复用部分前缀，写回和控制的变化要同步复测。"
MISS = "重叠段共用使差位和商位负载耦合，保留并行结构。"


def build(stop, ori, share, mid, mode, hold):
    s = cycle(1, 1, 2, 0, 1, 0)

    def chain(a, b):
        v = f"g[{a}]"
        for i in range(a + 1, b + 1):
            v = f"(p[{i}] & (g[{i}] | {v}))" if ori >> i & 1 else f"(g[{i}] | (p[{i}] & {v}))"
        return v

    def tag(i):
        return "(* keep *) " if hold >> i & 1 else ""

    g = chain(2, stop)
    w = f"""    {tag(0)}wire middle_g = {g};
    {tag(1)}wire middle_p = &p[{stop}:2];
"""
    s = s.replace("    genvar t;", w + "    genvar t;")
    a = s.index("        if (t == 4)")
    b = s.index("        end else begin : single_bit")
    value = [
        "middle_g | (middle_p & carry[2])",
        "(middle_g | middle_p) & (middle_g | carry[2])",
        "gen_mid | (pass_mid & carry[1])",
        "(pass_mid | gen_mid) & (carry[1] | gen_mid)",
    ][mid]
    extra = (
        ""
        if mid < 2
        else f"""            {tag(2)}wire gen_mid = middle_g | (middle_p & g[1]);
            {tag(3)}wire pass_mid = middle_p & p[1];
"""
    )
    s = s[:a] + f"""        if (t == {stop}) begin : shortcut
{extra}            assign carry[t+1] = {value};
""" + s[b:]
    a = s.index("    (* keep *) wire gh =")
    b = s.index("    // CO is")
    through = f"upper_p & middle_p" if share else "&p[7:2]"
    choice = [
        "(ph & gl) | gh",
        "upper_g | (upper_p & (middle_g | (middle_p & gl)))",
        f"upper_g | (upper_p & carry[{stop+1}])",
        "(gh | ph) & (gh | gl)",
    ][mode]
    s = (
        s[:a]
        + f"""    {tag(4)}wire upper_g = {chain(stop+1,7)};
    {tag(5)}wire upper_p = &p[7:{stop+1}];
"""
        + (
            f"""    {tag(6)}wire gh = upper_g | (upper_p & middle_g);
    {tag(7)}wire ph = {through};
"""
            if mode in (0, 3)
            else ""
        )
        + s[b:]
    )
    return s.replace("(ph & gl) | gh;", choice + ";")


def generate():
    for stop, mode, mid, hold in product([3, 4, 5], range(4), range(4), [0, 255, 207]):
        p = [stop, 200, 1, mid, mode, hold]
        yield p, build(*p)
    r = Random(128)
    for _ in range(106):
        p = [
            r.choice([4, 4, 4, 3, 5]),
            r.randrange(32) * 8,
            r.randrange(2),
            r.randrange(4),
            r.randrange(4),
            r.randrange(256),
        ]
        yield p, build(*p)
