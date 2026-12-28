"""Move divide-by-zero masking toward the dividend and selected quotient decisions.

When B=0 the remainder just shifts in A, regardless of each subtract decision.
Masking the low eight bits therefore clears the final remainder. Masking all
sixteen bits also clears every strict comparison and quotient bit.
"""

from run7 import parent
from random import Random

CASE = 4


def build(bits, gate, top, mask, style, order):
    s = parent(4)
    a = s.index("    wire [7:0] rem")
    k = "(* keep *) " if mask & 1 else ""
    z = "|B" if not order else "~(&bn)"
    rhs = "{16{valid}} & A" if bits == 16 else f"{{A[15:{bits}], A[{bits-1}:0] & {{{bits}{{valid}}}}}}"
    s = (
        s[:a]
        + f"    {k}wire valid = {z};\n    wire [15:0] dividend = {rhs};\n"
        + s[a:].replace("A[", "dividend[")
    )
    s = s[: s.index("    assign result =")]
    for i in range(9):
        use = gate >> i & 1
        carry = f"rem[{i+1}][7]"
        cond = (
            [
                f"{carry} | gh | (ph & low)",
                f"gh | (ph & low) | {carry}",
                f"({carry} | gh) | (ph & low)",
            ][style]
            if (top >> i & 1)
            else f"{carry} | gh | (ph & low)"
        )
        if use:
            cond = f"valid & ({cond})"
        start = s.index("        (* keep *) wire take =", s.index(f"begin : stage{i}"))
        end = s.index("        assign rem", start)
        q = "take" if use or bits == 16 or i < bits - 8 else "valid & take"
        keep = "" if mask & 2 and i == 0 or mask & 4 and i == 8 else "(* keep *) "
        s = s[:start] + f"        {keep}wire take = {cond};\n        assign q[{i}] = {q};\n" + s[end:]
    return s + """    assign result = {7'b0, q};
    assign odd = {8'b0, rem[0]};
endmodule
"""


def generate():
    r = Random(734)
    for _ in range(148):
        bits = r.choice([8, 8, 9, 12, 14, 15, 16, 16, 16])
        gate = r.choice([0, 0, 0, r.randrange(512), 256, 1, 511])
        k = (
            bits,
            gate,
            r.choice([1, 256, 511, r.randrange(512)]),
            r.randrange(8),
            r.randrange(3),
            r.randrange(2),
        )
        yield k, build(*k)
