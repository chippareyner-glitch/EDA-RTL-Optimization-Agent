"""Vary the write-enable polarity, storage addressing and read-port masks."""

from ptr_logic import build as pointer
from itertools import product

CASE = 6


def build(code, inverted, enable, select, clear, hold):
    order, alias = [((1, 2, 3), 3), ((1, 3, 2), 2), ((1, 3, 2), 1), ((1, 2, 3), 2)][code]
    s = pointer(order, alias, 0, 0, 0, 0)
    if inverted:
        s = s.replace("reg [1:0] ptr;", f"reg [1:0] addr;\n    wire [1:0] ptr = addr ^ 2'd{inverted};")
        s = s.replace("ptr <= 0;", f"addr <= 2'd{inverted};")
        for i in range(2):
            prefix = f"ptr[{i}] <= "
            stmt = s.split(prefix)[1].split(";")[0]
            v = "~(" + stmt + ")" if inverted >> i & 1 else stmt
            s = s.replace(prefix + stmt, f"addr[{i}] <= " + v)
    attr = "(* keep *) " if hold else ""
    s = s.replace(
        "    wire write_en = EN && !Rst && !RW;",
        [
            f"    {attr}wire write_en = EN && !Rst && !RW;",
            f"    {attr}wire inhibit = ~EN | Rst | RW;\n    wire write_en = ~inhibit;",
            f"    {attr}wire active = EN & ~Rst;\n    wire write_en = active & ~RW;",
            f"    {attr}wire request = ~Rst & ~RW;\n    wire write_en = request & EN;",
        ][enable],
    )
    if select:
        for i in range(1, 4):
            old = f"if (write_en && select_slot[{i}]) slot{i} <= dataIn;"
            if select == 1:
                new = f"slot{i} <= (!write_en || !select_slot[{i}]) ? slot{i} : dataIn;"
            else:
                new = f"slot{i} <= ({{4{{write_en & select_slot[{i}]}}}} & dataIn) | ({{4{{~(write_en & select_slot[{i}])}}}} & slot{i});"
            s = s.replace(old, new)
    old = "if (EN && (Rst || (~RW && EMPTY))) slot0 <= dataIn & {4{~Rst}};"
    if clear == 1:
        s = s.replace(old, "if ((EN & Rst) | (write_en & EMPTY)) slot0 <= {4{~Rst}} & dataIn;")
    if clear == 2:
        s = s.replace(
            old, "if (EN && Rst) slot0 <= 0;\n        else if (write_en && EMPTY) slot0 <= dataIn;"
        )
    if clear == 3:
        s = s.replace(old, "if (write_en && EMPTY) slot0 <= dataIn;\n        if (EN) zero <= Rst;")
        s = s.replace("reg read_valid;", "reg read_valid, zero;").replace(
            "select_slot[0]}} & slot0", "(EMPTY & ~zero)}} & slot0"
        )
    return s


def generate():
    for k in product([0, 1, 2, 3], range(4), range(4), [0, 1, 2], range(4), [0, 1]):
        if (k[2] > 1 and not k[5]) or (k[1] and k[0] > 1) or (k[1] and k[3] == 2):
            continue
        yield k, build(*k)
