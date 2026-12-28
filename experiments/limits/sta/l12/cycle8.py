"""An eight-step shift cycle plus a flag, retaining a decoded iteration for induction."""

from itertools import product
from run12 import parent
from phase_cycles import cycles

ORDERS = tuple(cycles(3))

CASE = 8
HYPOTHESIS = "用三位移位反馈回路和末拍或忙标记替代二进制递增器，降低八次迭代的控制代价。"
GUARD = "两条序列均遍历三位的全部状态，零码只用于空闲或末拍，解码回原计数供状态归纳证明。"
WIN = "短定长运算可以搜索遍历序列，解码仅用于证明状态对应，握手和停顿仍需逐拍检查。"
MISS = "短移位反馈的局部节省未能抵消末拍解码和全局映射变化。"


def build(seq, busy, form, flag, rst, guard):
    s = parent(8)
    order = ORDERS[seq]
    a, b = (("phase[1]", "phase[0]"), ("phase[0]", "phase[1]"))[seq]
    for t, v in enumerate(order):
        bit = (v >> 2) ^ int(not (v >> (1 - seq) & 1) or (v >> seq & 1))
        assert ((v << 1) & 7 | bit) == order[(t + 1) % 8]
    decode = "\n".join(f"            3'd{v}: step = 3'd{j};" for j, v in enumerate(order))
    active = "tag" if busy else "(tag | moving)"
    last = "tag & ~moving" if busy else "tag"
    fb = [f"phase[2] ^ (~{a} | {b})", f"phase[2] ~^ ({a} & ~{b})", f"phase[2] ^ ({b} | ~{a})"][form]
    s = (
        s.replace(
            """    reg [3:0] cnt;
    wire start_cnt = |cnt;""",
            f"""    // Shift through all eight codes. Zero also marks the idle phase.
    reg [2:0] phase;
    reg tag;
    wire moving = |phase;
    wire start_cnt = {active};
    wire feedback = {fb};
    // Logical iteration index for state comparison.
    reg [2:0] step;
    always @* begin
        case (phase)
{decode}
            default: step = 3'bxxx;
        endcase
    end""",
        )
        .replace(
            "wire last = cnt[3];",
            f"""wire last = {last};
    wire [3:0] cnt = {{last,step}};""",
        )
        .replace("~rst & (|cnt[2:0])", "~rst & moving")
    )
    marker = (
        ("initiate | advance", "~rst & (load | moving)")[flag]
        if busy
        else ("~rst & (phase == 3'd4)", "(~rst & phase[2]) & ~(|phase[1:0])")[flag]
    )
    shift = ("phase[1:0] & {2{~rst}}", "phase[1:0] & {2{advance}}")[rst]
    low = ("initiate | (advance & feedback)", "~rst & (load | (moving & feedback))")[guard]
    s = s[: s.index("        cnt[3] <=")] + f"""        tag <= {marker};
        phase[2:1] <= {shift};
        phase[0] <= {low};
""" + s[s.index("        res_valid <=") :]
    return s


def generate():
    for p in product(range(len(ORDERS)), range(2), range(3), range(2), range(2), range(2)):
        yield p, build(*p)
