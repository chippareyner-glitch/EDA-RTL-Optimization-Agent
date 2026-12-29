"""Register the active and hold strobes at opposite reset polarities."""

from itertools import product
from outgate7 import build as output

CASE = 7
HYPOTHESIS = "把有效与保持分别寄存在互补复位的触发器上，以一个控制寄存器换取 65 位输出保持逻辑的简化。"
GUARD = "保持必须与 valid[2] 互补且复位为一，若提前一级反相需延迟到同一拍。输出复位立即生效，逐拍检查有效和气泡。"
WIN = "大量相同保持选择器可以实测互补使能寄存器，保留综合后实际减少的单元。"
MISS = "额外控制位及极性转换开销抵消了输出保持门的节省。"


def build(inv, mode, regpol, phase, flagsmask, hold):
    s = output(inv, mode, regpol, 0, flagsmask)
    k = "(* keep *) " if hold else ""
    if phase == 0:
        control = f"""        {k}reg retain;
        always @(posedge clk or negedge rst_n)
            if (!rst_n) retain <= 1'b1;
            else retain <= ~valid[1];"""
    else:
        first = "valid[0]" if phase == 1 else "i_en"
        control = f"""        {k}reg [{phase}:0] bubbles;
        always @(posedge clk or negedge rst_n)
            if (!rst_n) bubbles <= {{{phase+1}{{1'b1}}}};
            else bubbles <= {{bubbles[{phase-1}:0], ~{first}}};
        wire retain = bubbles[{phase}];"""
    return s.replace("        wire retain = ~valid[2];", control)


def generate():
    for p in product(range(2), range(3), range(2), range(3), [32, 48], range(2)):
        yield p, build(*p)
