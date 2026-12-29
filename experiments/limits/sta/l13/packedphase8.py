"""Assign unused idle shift codes to a backpressured result."""

from itertools import product
from run13 import parent

CASE = 8
HYPOTHESIS = (
    "忙标志为零时三位移位码原本总是零。把停顿编码为 100 或另一非零码，省掉单独的有效位寄存器。"
)
GUARD = (
    "复位清空，末拍下一拍才产生有效，背压期间不接收新操作。停顿必须解码为计数零，观察计数供归纳证明。"
)
WIN = "用非活动相位记忆结果有效状态。复用移位反馈在零码和等待码均为零的性质，避免重复门控。"
MISS = "省掉一个触发器后，联合译码的开销更大，保留独立握手寄存器。"


def build(wait, mask, form, live, keep):
    s = parent(8).replace("output reg res_valid", "output wire res_valid")
    hit = ["phase[2]", "(|phase)", "(phase == 3'd4)"][live] if wait == 4 else "(|phase)"
    k = lambda i: "(* keep *) " if keep >> i & 1 else ""
    advance = ["tag & (|phase)", "(|phase[1:0]) | (phase[2] & tag)", "(|phase) & ~res_valid"][form]
    s = s.replace(
        "    wire moving = |phase;",
        f"""    // With tag clear, the idle phase is zero and the waiting code is {wait}.
    assign res_valid = ~tag & {hit};
    {k(0)}wire moving = {advance};""",
    )
    s = s.replace("wire [3:0] cnt = {last,step};", "wire [3:0] cnt = {last,step & {3{tag}}};")
    s = s.replace(
        "    always @(posedge clk) begin",
        f"""    {k(1)}wire pending = finish | (~rst & res_valid & ~res_ready);
    always @(posedge clk) begin""",
    )
    a = s.index("        phase[2:1] <=")
    b = s.index("        if (rst) begin", a)
    body = ""
    for i in range(3):
        # The feedback of state 4 is zero. Neither high bit shifts down.
        ctrl = "~rst" if (mask >> i & 1) else "advance"
        src = f"phase[{i-1}]" if i else "feedback"
        expr = f"({ctrl} & {src})"
        if not i:
            expr = "initiate | " + expr
        if wait >> i & 1:
            expr += " | pending"
        body += f"        phase[{i}] <= {expr};\n"
    return s[:a] + body + s[b:]


def generate():
    for mask, f, live, h in product(range(8), range(3), range(3), range(4)):
        p = [4, mask, f, live, h]
        yield p, build(*p)
    for wait, f, k in product([1, 2, 3, 5, 6, 7], [0, 2], range(4)):
        p = [wait, 0, f, 1, k]
        yield p, build(*p)
