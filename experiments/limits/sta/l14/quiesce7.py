"""Mask the data multiplexer during the asynchronous reset interval."""

from finish7 import build as close
from itertools import product

CASE = 7
OBSERVED = "复位时同时关断保持和数据通路，generic 面积降至 1954.568 µm²。两流程延时都是 415 ps。"
HYPOTHESIS = "异步复位期间输出寄存器不采样反馈。在这一段同时关断数据与保持路径，测试第二条流程能否也使用复合门。"
GUARD = "仅当复位有独立即时优先级时才允许屏蔽反馈。必须维持全部异步复位、复位释放、有效及气泡时序。"
WIN = "复位时显式静默反馈，复查两条综合流程实际采用的保持门，再测异步脉冲。"
MISS = "静默条件未消除第二条流程的选择器或引入新的反相器，保持原输出门控。"


def build(strobe, style, keep, order):
    s = close(1, 4, 0, 3, 0)
    for j, key in enumerate(["sample", "retain", "old_value", "next_value"]):
        k = "(* keep *) " if keep >> j & 1 else ""
        if j < 2:
            v = ["valid[2]", "~valid[2]"][j]
            q = ["", " & rst_n", " | ~rst_n"][(strobe // (3**j)) % 3]
            s = s.replace(f"wire {key} = {v};", f"{k}wire {key} = {v}{q};")
        else:
            s = s.replace(
                ("(* keep *) " if j == 2 else "") + f"wire [64:0] {key} =", k + f"wire [64:0] {key} ="
            )
    a = s.index("                result_q <= ~")
    b = s.index(";", a)
    old = "{65{retain}}"
    new = "{65{sample}}"
    pairs = [(old, "old_value"), (new, "next_value")]
    if order:
        pairs.reverse()
    if style == 0:
        expr = "~(" + " | ".join(f"({x} & {y})" for x, y in pairs) + ")"
    if style == 1:
        expr = "~(" + " & ".join(f"(~{x} | {y})" for x, y in pairs) + ")"
    if style == 2:
        expr = " & ".join(f"(~{x} | ~{y})" for x, y in pairs)
    return s[:a] + "                result_q <= " + expr + s[b:]


def generate():
    for p in product([1, 2, 3, 4, 6, 8], range(3), [0, 3, 4, 7, 12, 15], range(2)):
        yield p, build(*p)
