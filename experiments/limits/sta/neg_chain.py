"""Seed conditional negation with the enable or fold it into each parallel prefix."""

from radix_fast import make
from radix import divider
from itertools import product


def radix(cut, method, flags, control, typ):
    s = make(1, flags, 0, typ, 0, 0) if method == 2 else divider(1, method, flags, 1, 0, typ)
    s = s.replace("        integer i;\n", "")
    a = s.rfind("\n", 0, s.index("wire gl =")) + 1
    e = (
        s.index("    wire CO =", a)
        if "    wire CO =" in s
        else s.rfind("\n", 0, s.index("wire CO =")) + 1
    )
    k = lambda n: "(* keep *) " if flags & n else ""
    expr = f"g[{cut}]"
    for j in range(cut + 1, 8):
        expr = f"g[{j}] | (p[{j}] & ({expr}))"
    mid = f"""    {k(1)}wire gl = carry[{cut}];
    {k(2)}wire gh = {expr};
    {k(2)}wire ph = &p[7:{cut}];
"""
    s = s[:a] + mid + s[e:]
    if control & 1:
        for j in range(1, 8):
            s = s.replace(
                f"(enable & (|value[{j - 1}:0]))", f"(|({{{j}{{enable}}}} & value[{j - 1}:0]))"
            )
    if control & 2:
        # Both saved sign bits are written together on load.
        s = s.replace("wire initiate = ~rst & load;", "(* keep *) wire initiate = ~rst & load;")
        s = s.replace(
            "wire hold = ~rst & ~load & ~start_cnt;",
            "wire hold = ~rst & ~start_cnt & (res_valid | ~opn_valid);",
        )
        s = s.replace("~rst & start_cnt & ~last", "~rst & (|cnt[2:0])")
    return s


def generate(i):
    assert i == 8
    for a in product([3, 4, 5, 6], [1, 2], [0, 2, 3, 7], [0, 1, 2, 3], [0, 1]):
        yield "nc-" + "-".join(map(str, a)), radix(*a)
