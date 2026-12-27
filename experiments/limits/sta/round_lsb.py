"""Factor the tie case out of the carry to bit 1 and share the low-order guard."""

from modes import mode
from itertools import product


def make(cut, ctrl, carry, arith, attr):
    s = mode((9, 15), ctrl, 0, 0)
    a = s.index("        wire g0")
    b = s.index("    end else begin", a)
    term = [
        "x[0] & up",
        "x[0] & (m1 ? ((m0 ^ sign_i) & (r | s)) : (r & (m2 | ~m0)))",
        "x[0] & ((m1 & (m0 ^ sign_i) & (r | s)) | (r & (m2 | (~m1 & ~m0))))",
        "x[0] & ~y[0]",
    ][carry]
    k = lambda mask: "(* keep *) " if mask & attr else ""
    t = f"""        assign y[0] = x[0] ^ up;
        {k(1)}wire first = {term};
        {k(2)}wire hi = first & (&x[{cut - 1}:1]);
"""
    for lo, end, st in [(1, cut - 1, "first"), (cut, 23, "hi")]:
        if arith == 0:
            t += f"        assign y[{end}:{lo}] = x[{end}:{lo}] + {st};\n"
        else:
            for i in range(lo, end + 1):
                c = (
                    st
                    if i == lo
                    else f"(&{{x[{i - 1}:{lo}],{st}}})"
                    if arith == 1
                    else f"({st} & (&x[{i - 1}:{lo}]))"
                )
                t += f"        assign y[{i}] = x[{i}] ^ {c};\n"
    return s[:a] + t + s[b:]


def generate(i):
    assert i == 2
    for a in product([8, 9, 10, 11, 12, 13], [1, 5, 6, 7], range(4), [0, 1, 2], [2, 3]):
        yield "lsb-" + "-".join(map(str, a)), make(*a)
