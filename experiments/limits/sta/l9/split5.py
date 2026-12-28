"""Factor qualification of retained high bits around the last carry."""

from random import Random
from front5 import build as base

CASE = 5
HYPOTHESIS = "最高两位只依赖前值和末段进位。利用进位有效蕴含保留，尝试将保留使能推迟到高位运算之后。"
GUARD = "仅在非零进位蕴含 retain 时能后移门控。保留输入无效拍、输出脉冲和异步复位的逐拍语义。"
WIN = "尝试高位与进位的共同前缀，继续核对停顿时的高位保持。"
MISS = "保留原高位合成，下一轮应分析中间组的传播扇出。"


def build(positive, raw, mode, ctrl, low, high, pass8, keep):
    s = base(positive, raw, ctrl, 2, 6, mode, 15, 0, 0)
    p = ["p", "raw_p", "half_sum"][pass8]
    s = s.replace("wire pass8 = &p[7:6];", f"wire pass8 = &{p}[7:6];")
    t = s.index("    wire [9:0] total")
    keep = lambda n, m=keep: "(* keep *) " if m >> n & 1 else ""
    tag = "data_out[8]" if not ctrl & 2 else "prev[8]"
    upper = [
        f"prev[9] | (co & {tag})",
        "retain & (data_out[9] | (data_out[8] & co))",
        f"prev[9] | (gen8 & {tag}) | (pass8 & {tag} & c[6])",
        f"prev[9] | (gen8 & {tag}) | (via & c[6])",
    ][high]
    lower = [
        "prev[8] ^ co",
        "retain & (data_out[8] ^ co)",
        "(prev[8] | co) & ~(co & prev[8])",
        "(prev[8] | co) & ~(co & data_out[8])",
        "(prev[8] ^ gen8) ^ ((pass8 & ~gen8) & c[6])",
    ][low]
    defs = (
        (f"    {keep(0)}wire via = pass8 & {tag};\n" if high == 3 else "")
        + f"    {keep(1)}wire bit9 = {upper};\n    {keep(2)}wire bit8 = {lower};\n    wire [9:0] total = {{bit9, bit8, low}};\n"
    )
    return s[:t] + defs + s[s.index("    always @", t) :]


def generate():
    from itertools import product

    for low, high, p, ctrl in product(range(5), range(4), range(3), [1, 3]):
        k = (222, 94, 152, ctrl, low, high, p, 0)
        yield k, build(*k)
    r = Random(957)
    for _ in range(312):
        k = tuple(
            r.choice(q)
            for q in (
                [222, 222, 222, 221, 4, 252, r.randrange(256)],
                [94, 94, 94, 30, 126, 222],
                [152, 152, 152, 156, 24, 220],
                [0, 1, 3, 3],
                range(5),
                range(4),
                [0, 0, 1, 2],
                range(8),
            )
        )
        yield k, build(*k)
