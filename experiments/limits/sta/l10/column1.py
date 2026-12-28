"""Pair both columns of the upper 2x2 selection and share one with the next lane."""

from run10 import parent
from itertools import product
from random import Random
from shared1 import GUARD

CASE = 1
HYPOTHESIS = "在高半区用两个并行选择器产生奇偶移位列，奇数列再共享给下一行，避免正极性三积项门过慢。"
WIN = "大扇入门过慢时，将高半区分解为并行的两列，注意下一行可共享的列。"
MISS = "串联两级选择器无法追平译码后的低延时门，停止该形状。"


def build(styles, pin, ctrl, cross, pos):
    s = parent(1)
    a, b = s.index("    wire pair"), s.index("    assign out[4]")

    def mux(v, p, q, form):
        return [
            f"{v} ? {p} : {q}",
            f"({v} & {p}) | (~{v} & {q})",
            f"(~{v} | {p}) & ({v} | {q})",
            f"{q} ^ ({{{v}}} & ({q} ^ {p}))",
        ][form]

    k = lambda i: "(* keep *) " if pin >> i & 1 else ""
    c = f"ctrl[{1-cross}]"
    even = mux(c, f"in[{6-cross}]", "in[4]", styles[0])
    odd = mux(c, "in[7]", f"in[{5+cross}]", styles[1])
    z = mux(f"ctrl[{cross}]", "pair", "even", styles[2])
    s = s[:a] + f"""    {k(0)}wire even = {even};
    {k(1)}wire pair = {odd};
    {k(2)}wire z0 = ~({z});
""" + s[b:]
    old = "n3 & (ctrl[0] | pair) & (n1 | in[6])"
    if cross:
        s = s.replace(old, "(d0 & in[5]) | (d1 & in[6]) | (d2 & in[7])")
        s = s.replace(
            "(d0 & in[6]) | (d1 & in[7])", ["~ctrl[1] & pair", "(d0 & in[6]) | (d1 & in[7])"][pos]
        )
    elif pos:
        s = s.replace(old, "(~ctrl[0] & pair) | (d1 & in[6])")
    if ctrl & 1:
        s = s.replace("~(~ctrl[0] | ctrl[1])", "~(d0 | ctrl[1])")
    if ctrl & 2:
        s = s.replace("~(ctrl[0] | ~ctrl[1])", "~(ctrl[0] | d0)")
    return s


def generate():
    for styles in product(range(3), repeat=3):
        for pin in [0, 3, 7]:
            for x in range(2):
                k = (list(styles), pin, 0, x, 0)
                yield k, build(*k)
    r = Random(111)
    for _ in range(116):
        k = (
            [r.randrange(4) for _ in range(3)],
            r.randrange(8),
            r.randrange(4),
            r.randrange(2),
            r.randrange(2),
        )
        yield k, build(*k)
