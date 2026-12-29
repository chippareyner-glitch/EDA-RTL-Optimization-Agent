"""Use independent carry trees for input and output negation."""

from run14 import parent
from random import Random

CASE = 8
OBSERVED = "输入和输出分开取负后，最佳样本仍多 0.266 µm² 和 4 ps。"
HYPOTHESIS = "除数取负、被除数取绝对值和商余取负的使能到达时间不同，分别选择传播树与最高位公式。"
GUARD = "除数的取负仅在装入时确定，输出取负必须保留当前 sign。最高位要覆盖 0 和 128。"
WIN = "按各自使能时序拆分条件取负函数，并在最终写回路径上复测。"
MISS = "条件取负的局部改写未改善当前试减与写回组合。"


def build(cut, style, msb, paths):
    s = parent(8)
    a = s.index("    function automatic")
    b = s.index("    wire [7:0] abs_in")
    extra = s[a:b].replace("conditional_neg", "transform")
    for i in range(1, 8):
        terms = [f"(|value[{min(i,j+cut)-1}:{j}])" for j in range(0, i, cut)]
        v = " | ".join(terms)
        if style == 0:
            q = f"enable & ({v})"
        if style == 1:
            q = " | ".join("(enable & " + e + ")" for e in terms)
        if style == 2:
            q = f"|({{{i}{{enable}}}} & value[{i-1}:0])"
        line = next(t for t in extra.splitlines() if f"transform[{i}]" in t)
        extra = extra.replace(line, f"            transform[{i}] = value[{i}] ^ ({q});")
    back = s[b:]
    for k, n in enumerate(["divisor", "dividend", "r", "SR[7:0]"]):
        if paths >> k & 1:
            back = back.replace("conditional_neg(" + n + ",", "transform(" + n + ",")
    old = back.split("NEG_DIVISOR <= ")[1].split(";")[0]
    if msb:
        high = [
            "",
            "(divisor[7] ^ any_lo) | (sign & divisor[7])",
            "divisor[7] ? (sign | ~any_lo) : any_lo",
            "(~divisor[7] & any_lo) | (divisor[7] & (sign | ~any_lo))",
        ][msb]
        back = back.replace("NEG_DIVISOR <= " + old, "NEG_DIVISOR <= {div_msb, div_signed[6:0]}")
        back = f"""    wire [7:0] div_signed = {old};
    wire any_lo = |divisor[6:0];
    wire div_msb = {high};
""" + back
    return s[:b] + extra + back


def generate():
    r = Random(14811)
    for i in range(300):
        p = [r.randint(1, 7), r.randrange(2), r.randrange(4), r.randrange(1, 16)]
        yield p, build(*p)
