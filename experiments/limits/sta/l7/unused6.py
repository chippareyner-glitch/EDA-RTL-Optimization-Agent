"""Use disjoint data and hold masks, allowing free slots to receive zero.

After a transition, live slots and the popped word must survive. On a push
only the slot at the old depth needs to capture dataIn. All higher slots
may receive either dataIn or zero on any enabled clock.
"""

from run7 import parent
from random import Random

CASE = 6


def build(polar, guard, hold, mode, keep, reset, code, flip):
    s = parent(6)
    decl = "    reg [3:0] inverted, slot1, slot2, slot3;"
    regs = ["inverted"] + [f"inv{i}" if polar >> i - 1 & 1 else f"slot{i}" for i in range(1, 4)]
    lines = "    reg [3:0] " + ", ".join(regs) + ";\n"
    for i in range(1, 4):
        if regs[i] != f"slot{i}":
            lines += f"    wire [3:0] slot{i} = ~{regs[i]};\n"
    s = s.replace(decl + "\n", lines)
    a = s.index("    wire w1 =")
    b = s.index("    wire keep0 =")
    defs = ""
    for i in range(1, 4):
        bit = 1 << (i - 1)
        top = ["", "levels[1]", "levels[2]", "FULL"][i]
        rd = ["", "rd1", "rd2", "(levels[2] & ~FULL)"][i]
        high = ["", "levels[0]", "levels[1]", "levels[2]"][i]
        write = f"EN & ~{top}"
        save = f"~EN | {top}"
        if guard & bit:
            write = [
                f"EN & {rd}",
                f"EN & {high} & ~{top}",
                f"EN & (~{top} & {high})",
                f"EN & ~RW & ~{top}",
            ][mode]
        if hold & bit:
            if i == 3:
                save = "~EN | full_now"
            elif mode == 1:
                save = f"~EN | ({top} & {high})"
            elif mode == 2:
                save = f"~EN | (~{rd} & {high})"
            else:
                save = f"~EN | ({top} & ~Rst)"
        if reset & bit:
            write = f"({write}) & ~Rst"
        k = "(* keep *) " if keep & bit else ""
        defs += f"    {k}wire w{i} = {write};\n"
        k = "(* keep *) " if keep & bit << 3 else ""
        defs += f"    {k}wire save{i} = {save};\n"
        data = f"({{4{{w{i}}}}} & dataIn)"
        retained = f"({{4{{save{i}}}}} & slot{i})"
        expr = f"{data} | {retained}" if not flip & bit else f"{retained} | {data}"
        if polar & bit:
            expr = f"~({expr})"
        s = s.replace(f"slot{i} <= w{i} ? dataIn : slot{i};", f"{regs[i]} <= {expr};")
    s = s[:a] + defs + s[b:]
    if code & 1:
        s = s.replace("EMPTY & full_now", "EMPTY & levels[1]")
    if code & 2:
        s = s.replace("FULL & levels[2]", "FULL & levels[1]")
    return s


def generate():
    r = Random(763)
    for polar in [1, 2, 3, 4, 6, 7]:
        for guard in [0, 3, 7]:
            for mode in range(4):
                for keep in [0, 63]:
                    k = (polar, guard, 0, mode, keep, 0, 0, 0)
                    yield k, build(*k)
    for _ in range(407):
        k = tuple(
            r.choice(q)
            for q in (
                [1, 2, 3, 4, 5, 6, 7, 7, 7],
                [0, 3, 4, 7, 7, r.randrange(8)],
                range(8),
                range(4),
                [0, 0, 7, 56, 63, 63, r.randrange(64)],
                [0, 0, 0, 0, 7, r.randrange(8)],
                range(4),
                range(8),
            )
        )
        yield k, build(*k)
