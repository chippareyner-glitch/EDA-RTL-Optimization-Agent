"""Reuse the noncanonical occupancy code at reset to suppress the read port."""

from compact_stack import make as stack
from itertools import product


def make(reset, first, full, outh, keep):
    s = stack(0, 0, 1, 1, 1)
    bit = 2 if reset != 2 else 1
    if reset:
        s = s.replace("levels <= 0;", f"levels <= 3'd{1 << bit};")
        s = s.replace(
            "FULL & levels[0],levels",
            (
                "FULL & levels[0],levels[2]&levels[0],levels[1:0]"
                if bit == 2
                else "FULL & levels[0],levels[2],levels[1]&levels[0],levels[0]"
            ),
        )
        s = s.replace(
            "if (EN && (Rst || (~RW && EMPTY))) slot0 <= dataIn & {4{~Rst}};",
            "if (write_en && EMPTY) slot0 <= dataIn;",
        )
        s = s.replace("select_slot[0]}} & slot0", f"(~levels[{bit}] & EMPTY)}}}} & slot0")
    push = ["pos[0] | ~full_now", "pos[0] | ~pos[1]", "pos[0] | ~pos[2]", "pos[0] | ~FULL"][first]
    if first == 3 and not reset:
        return None
    if first == 3:
        push = "pos[0] | ~pos[1]"
    s = s.replace("pos[0] | ~full_now", push)
    f = ["EMPTY & full_now", "EMPTY & pos[1]", "EMPTY & pos[2]", "pos[3] & ~pos[2]"][full]
    s = s.replace("EMPTY & full_now", f)
    if outh:
        # No successful read is possible at the full state.
        s = s.replace("select_slot[3]}} & slot3", "pos[2]}} & slot3")
    if keep & 1:
        s = s.replace("wire write_en", "(* keep *) wire write_en")
    if keep & 2:
        s = s.replace("wire [3:0] select_slot", "(* keep *) wire [3:0] select_slot")
    return s


def generate(i):
    assert i == 6
    for a in product(range(3), range(3), range(4), range(2), [0, 1, 2]):
        yield "reset" + "".join(map(str, a)), make(*a)
