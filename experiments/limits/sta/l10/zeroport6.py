"""Clear unused slots on a pop and remove read address terms."""

from random import Random
from run10 import parent

CASE = 6
HYPOTHESIS = "出栈时将尚未使用的高槽清零，读端用单个占用位选中已弹出的字，去掉相邻两位的译码。"
GUARD = "使能关闭要保留上次输出。复位清除参与直读的槽，弹出的字必须保留，FULL 在复位保持。"
WIN = "利用空闲槽的写入自由度缩短读端路径，同时检查写端时序。"
MISS = "空槽清零引入额外的写控制，改查占用标志的编码。"


def build(inv, flip, mask, write, kind, hold, mode):
    s = parent(6)
    a = s.index("    reg [3:0] inverted")
    b = s.index("    wire keep0")
    c = s.index("        inverted <=")
    d = s.index("        if (EN) state")
    names = [f"bank{i}" for i in range(4)]
    ops = [("~" if inv >> i & 1 else "") for i in range(4)]
    defs = "    reg [3:0] " + ", ".join(names) + ";\n"
    for i in range(4):
        defs += f"    wire [3:0] slot{i} = {ops[i]}bank{i};\n"
    defs += """    reg read_valid;
    wire pop = RW & ~EMPTY;
    // During a valid read all slots above the old top either
    // contribute zero or remain deselected. The old top is retained.
"""
    if flip:
        defs += f"    wire [3:0] data = dataIn ^ 4'd{flip};\n"
    data = "data" if flip else "dataIn"
    attr = lambda j: "(* keep *) " if hold >> j & 1 else ""
    code = ""
    terms = []
    for i in range(4):
        clear = mask >> i & 1 or i == 0
        full = f"levels[{i}]" if i < 3 else "FULL"
        prev = f"levels[{i-1}]" if i else "1'b1"
        lvl = f"~{full}" if i else "EMPTY"
        if i == 3:
            lvl = "1'b1" if clear else prev
        elif not clear:
            lvl = f"({prev} & {lvl})"
        defs += f"    {attr(i)}wire rd{i} = {lvl};\n"
        terms.append(f"({{4{{rd{i}}}}} & slot{i})")
        if clear:
            w = f"EN & ~Rst & ~{full}"
            if i:
                w += [" & ~RW", f" & {prev}", " & ~RW & " + prev][write]
            save = f"~EN | (~Rst & {full})"
            defs += f"    {attr(i+4)}wire w{i} = {w};\n    wire save{i} = {save};\n"
            x = f"({{4{{w{i}}}}} & {data})"
            y = f"({{4{{save{i}}}}} & slot{i})"
            if not i and flip:
                x = f"({x} | ({{4{{EN & Rst}}}} & 4'd{flip}))"
            v = f"{x} | {y}" if not kind >> i & 1 else f"{y} | {x}"
        else:
            v = f"(EN & ~{full}) ? {data} : slot{i}"
        code += f"        bank{i} <= {ops[i]}({v});\n"
    if mode:
        terms[1], terms[mode] = terms[mode], terms[1]
    x = " | ".join(terms)
    defs += (
        f"    wire [3:0] word = {x};\n    assign dataOut = read_valid ? (word ^ 4'd{flip}) : 4'hx;\n"
    )
    return s[:a] + defs + s[s.index("    wire lo =", b) : c] + code + s[d:]


def generate():
    r = Random(1006)
    for inv in range(16):
        for w in range(3):
            k = (inv, 0, 6, w, 0, 0, 0)
            yield k, build(*k)
    for _ in range(235):
        k = (
            r.randrange(16),
            r.choice([0, 0, 0, 15]),
            r.choice([6, 6, 6, 6, 2, 4, 14]),
            r.choice([0, 0, 1, 2]),
            r.randrange(16),
            r.randrange(256),
            r.choice([0, 2, 3]),
        )
        yield k, build(*k)
