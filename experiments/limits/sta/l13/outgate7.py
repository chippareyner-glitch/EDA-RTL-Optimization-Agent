"""Jointly choose polarity and feedback form around the 65 identical output enables."""

from itertools import product
from flags7 import build as flags

CASE = 7
HYPOTHESIS = "输出有 65 个相同使能的保持选择器。改变末级寄存极性，让末级保持逻辑有机会映射为复合门。"
GUARD = (
    "异步清零与使能延时不变，物理负极性保存时必须异步置一。气泡期间输出保持，参数化后备分支保留原版。"
)
WIN = "重复的保持端可以先考虑输出和前级极性，再比较单元面积与关键路径。"
MISS = "映射器把保持逻辑重新规范为选择器，或反相代价超过节省的门。"


def build(inv, mode, regpol, keep, flagsmask):
    s = flags(15, flagsmask)
    a = s.index("        reg [64:0] result_q;")
    b = s.index("        begin : chunk0")
    v = "valid[2]"
    k = lambda i: "(* keep *) " if keep >> i & 1 else ""
    src = "~last_sum" if regpol else "last_sum"
    tag = "~" if inv else ""
    a1 = f"({{65{{sample}}}} & {src})"
    a2 = "({65{retain}} & result)"
    body = [
        f"{tag}({a1} | {a2})",
        f"{tag}({a2} | {a1})",
        f"{tag}(({{65{{retain}}}} | {src}) & ({{65{{sample}}}} | result))",
        f"{tag}(sample ? {src} : result)",
    ][mode]
    reset = "~65'd0" if inv else "0"
    code = f"""        reg [64:0] result_q;
        wire [64:0] last_sum;
        {k(0)}wire sample = {v};
        {k(1)}wire retain = ~{v};
        assign result = {tag}result_q;
        always @(posedge clk or negedge rst_n) begin
            if (!rst_n) begin
                valid <= 0;
                o_en <= 0;
                result_q <= {reset};
            end else begin
                valid <= {{valid[1:0], i_en}};
                o_en <= valid[2];
                result_q <= {body};
            end
        end

"""
    s = s[:a] + code + s[b:]
    import re

    def invert(m):
        e = m[1]
        return "r3 <= ~(" + e + ");"

    if regpol:
        s = re.sub(r"r3 <= ([^;]*);", invert, s)
    return s.replace("assign final_sum[", "assign last_sum[")


def generate():
    for p in product(range(2), range(4), range(2), range(4), [32, 48]):
        yield p, build(*p)
