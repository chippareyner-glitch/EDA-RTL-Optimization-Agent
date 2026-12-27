"""Four write locations plus the separately held FULL bit form a three-bit state."""

from itertools import permutations, product
from compact_stack import make as base


def make(order, alias, form, keep, rd):
    s = base(0, 0, 1, 1, 1)
    a = s.index("    reg [2:0] levels;")
    b = s.index("    reg [3:0] slot0", a)
    attr = lambda n: "(* keep *) " if keep & n else ""
    E = [0, *order, alias]
    dec = [f"(ptr == 2'd{x})" for x in E[:4]]
    no = E.index(alias)
    dec[no] = f"({dec[no]} & ~FULL)"
    truth = ", ".join(reversed(dec))
    s = (
        s[:a]
        + f"""    reg [1:0] ptr;
    {attr(1)}wire [3:0] select_slot = {{{truth}}};
    assign EMPTY = ~|ptr;
    wire full_now = FULL & ~EMPTY;
    wire [3:0] pos = {{full_now, full_now | select_slot[3],
                      full_now | (|select_slot[3:2]), ~EMPTY}};
"""
        + s[b:]
    )
    if rd:
        a = s.index("    wire [3:0] word")
        b = s.index("    assign dataOut", a)
        direct = [f"slot{E.index(n)}" for n in range(4)]
        s = (
            s[:a]
            + f"""    wire [3:0] word = ptr[1] ? (ptr[0] ? {direct[3]} : {direct[2]})
                              : (ptr[0] ? {direct[1]} : {direct[0]});
"""
            + s[b:]
        )
    s = s.replace("levels <= 0;", "ptr <= 0;")
    s = s.replace("wire write_en", attr(2) + "wire write_en")
    a = s.index("                levels[0]")
    b = s.index("                read_valid <= pop", a)
    state = ["EMPTY", "select_slot[1]", "select_slot[2]", "select_slot[3]", "full_now"]
    t = ""
    for i in [0, 1]:

        def bit(values):
            ones = [state[j] for j, d in enumerate(values) if d >> i & 1]
            zeros = [state[j] for j, d in enumerate(values) if not d >> i & 1]
            if form and len(ones) > len(zeros):
                return "~(" + " | ".join(zeros) + ")"
            return "(" + " | ".join(ones) + ")"

        push = bit(E[1:] + [E[4]])
        pop = bit([0] + E[:4])
        t += f"                ptr[{i}] <= RW ? {pop} : {push};\n"
    t += "                FULL <= RW ? (EMPTY & full_now) : (select_slot[3] | full_now);\n"
    return s[:a] + t + s[b:]


def generate(i):
    assert i == 6
    for a in product(list(permutations([1, 2, 3]))[:3], [1, 2, 3], [0, 1], [0, 1, 2], [0, 1]):
        yield "gray-" + "".join(map(str, (*a[0], *a[1:]))), make(*a)
