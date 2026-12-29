"""Schedule the two high-data strobes separately from the low trial."""

from zeroprop8 import build as high, GUARD
from itertools import product
from random import Random
import re

CASE = 8
OBSERVED = "高位提前选通后，低两位继续用完整进位选择。相对前一组再节省 0.133 µm²。"
HYPOTHESIS = "高位提前选择后，两条晚路径分别经过第 0、1 位的翻转或第 3 位的选择。针对低位调整选择形式和高段门控。"
WIN = "在高段差确定为零的支路上独立移走晚进位，单独处理不能使用该性质的低位。"
MISS = "独立改变低段两位会破坏比较器与高位写回的复用，保留原来的低位翻转。"


def build(low, gate, side, keep, form):
    s = high(gate, side, 0, keep)
    s = s.replace("    wire use_sub = CO;\n", "")
    s = s.replace(
        "    wire [7:0] next_r;",
        """    // If CO=1 and gh=0, ph & gl are both one. Each high pair
    // propagates without generating. The high difference then vanishes.
    wire [5:0] next_r;""",
    )
    s = re.sub(r"    assign next_r\[[67]\] = .*;\n", "", s)
    for j in (0, 1):
        old = f"r[{j}] ^ (CO & delta[{j}])"
        x, y = f"r[{j}]", f"sub[{j}]"
        expr = [old, f"CO ? {y} : {x}", f"(CO & {y}) | (~CO & {x})", f"(~CO | {y}) & (CO | {x})"][
            low >> (2 * j) & 3
        ]
        s = s.replace(old, expr)
    if form & 1:
        s = s.replace("CO ? sub[3] : r[3]", "(CO & sub[3]) | (~CO & r[3])")
    if form & 2:
        s = s.replace("r[5] ^ (CO & delta[5])", "CO ? sub[5] : r[5]")
    if form & 4:
        s = s.replace("(advance & gh & sub[2])", "(gh & (advance & sub[2]))")
    if form & 8:
        s = s.replace("(stay & gh & sub[6])", "(gh & (stay & sub[6]))")
    return s


def generate():
    for p in product(range(16), [20, 16, 28], [7, 6], [21, 16], [0, 1]):
        yield p, build(*p)
    r = Random(1485)
    for _ in range(153):
        p = [
            r.choice([0, 0, 1, 4, 5, r.randrange(16)]),
            r.choice([20, 20, 20, 16, 28, 52]),
            r.choice([6, 7, 7, 7]),
            r.choice([21, 21, 16, r.randrange(32)]),
            r.randrange(16),
        ]
        yield p, build(*p)
