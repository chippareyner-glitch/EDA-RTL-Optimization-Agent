"""Separate pop read decoding from the aliased full-stack write inhibit."""

from random import Random
from stack_ports import build as ports

CASE = 6


def build(code, inv, wr, full, ff, addr, keep, mux):
    s = ports(code, inv, wr, 0, 1, keep & 1)
    alias = [3, 2, 1, 2][code]
    slot = [3, 3, 1, 2][code]
    if ff:
        s = s.replace("output reg FULL", "output FULL").replace(
            "    wire [3:0] select_slot",
            "    reg full_n;\n    assign FULL = ~full_n;\n    wire [3:0] select_slot",
        )
        expr = s.split("FULL <= ")[1].split(";")[0]
        s = s.replace(f"FULL <= {expr};", f"full_n <= ~({expr});")
    k = lambda j: "(* keep *) " if keep & j else ""
    if addr:
        s = s.replace(
            f"{{select_slot[{slot}]}}}} & slot{slot}", f"{{(ptr == 2'd{alias})}}}} & slot{slot}"
        )
    if full:
        expr = ["", "write_en & ~FULL", "~(~EN | RW | Rst | FULL)", "EN & ~Rst & ~(RW | FULL)"][full]
        s = s.replace(
            "    wire [3:0] word", f"    {k(2)}wire can_write = {expr};\n    wire [3:0] word"
        )
    for i in range(1, 4):
        old = f"if (write_en && select_slot[{i}]) slot{i} <= dataIn;"
        w = (
            f"can_write & (ptr == 2'd{alias})"
            if i == slot and full
            else f"write_en & select_slot[{i}]"
        )
        if mux == 1:
            new = f"slot{i} <= ({{4{{{w}}}}} & dataIn) | ({{4{{~({w})}}}} & slot{i});"
        elif mux == 2:
            new = f"slot{i} <= ~({w}) ? slot{i} : dataIn;"
        elif mux == 3:
            new = f"slot{i} <= ({{4{{select_slot[{i}]}}}} & push_data) | ({{4{{~({w})}}}} & slot{i});"
        else:
            new = f"if ({w}) slot{i} <= dataIn;"
        s = s.replace(old, new)
    if mux == 3:
        s = s.replace(
            "    wire [3:0] word",
            f"    {k(4)}wire [3:0] push_data = dataIn & {{4{{write_en}}}};\n    wire [3:0] word",
        )
        s = s.replace(
            "if ((EN & Rst) | (write_en & EMPTY)) slot0 <= {4{~Rst}} & dataIn;",
            "slot0 <= ({4{EMPTY}} & push_data) | ({4{~((EN & Rst) | (write_en & EMPTY))}} & slot0);",
        )
    return s


def generate():
    rng = Random(146)
    for _ in range(550):
        k = tuple(
            rng.choice(opts)
            for opts in (
                [0, 0, 0, 1, 1, 2, 3],
                [0, 0, 1, 2, 3],
                [0, 1, 1, 2, 3],
                [0, 1, 1, 2, 3],
                [0, 1],
                [0, 1, 1],
                range(8),
                range(4),
            )
        )
        yield k, build(*k)
