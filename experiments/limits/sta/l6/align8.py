"""Form the shifted base and shift-dependent bit changes before committing the quotient."""

from random import Random
from tail8 import build as base

CASE = 8


def build(cut, split, hold, form, flag, style, mode, mask, head):
    s = base(cut, split, 11, 1, 2, 2, style, 2, 0)
    a = s.index("    // When idle")
    b = s.index("    always @(posedge clk)", a)
    keep = lambda i: "(* keep *) " if hold >> i & 1 else ""
    cm = lambda p: [
        f"{p} & CO",
        f"({p} & gh) | ({p} & ph & gl)",
        f"{p} & (gh | (ph & gl))",
        f"({p} & gh) | (({p} & gl) & ph)",
    ][flag]
    mid = f"""    {keep(0)}wire shifted_sub = {cm('advance')};
    {keep(1)}wire last_sub = {cm('finish')};
    {keep(2)}wire stay = hold | finish;
    {keep(3)}wire [7:0] sub = r ^ delta;
    // The unshifted remainder is visible when held or on the final step.
    {keep(4)}wire [6:0] base_r = ({{7{{advance}}}} & r[6:0]) | ({{7{{stay}}}} & r[7:1]);
    {keep(5)}wire [6:0] changes = ({{7{{shifted_sub}}}} & delta[6:0]) | ({{7{{last_sub}}}} & delta[7:1]);
    {keep(6)}wire [6:0] step_r = ({{7{{advance}}}} & delta[6:0]) | ({{7{{finish}}}} & delta[7:1]);
    {keep(7)}wire [7:0] moved = ({{8{{advance | finish}}}} & sub) | ({{8{{hold}}}} & r);
"""
    s = s[:a] + mid + s[b:]
    s = s.replace("(last & CO & ~rst)", "last_sub").replace("(advance & CO)", "shifted_sub")
    a = s.index("        SR[8] <=")
    lo = [
        "(stay & r[0]) ^ (last_sub & delta[0])",
        "(last_sub & sub[0]) | ((stay & ~last_sub) & r[0])",
        "(stay & (r[0] ^ (last_sub & NEG_DIVISOR[0])))",
    ][head]
    s = s[:a] + f"""        SR[8] <= (initiate & magnitude[7]) | (advance & SR[7]) | ({lo});
"""
    expr = [
        "base_r[i] ^ changes[i]",
        "base_r[i] ^ (step_r[i] & CO)",
        "(shifted_sub & sub[i]) | (last_sub & sub[i+1]) | (~CO & base_r[i]) | (hold & r[i+1])",
        "(shifted_sub & sub[i]) | (last_sub & sub[i+1]) | (~(shifted_sub | last_sub) & base_r[i])",
        "(advance & (r[i] ^ (CO & delta[i]))) | (stay & (r[i+1] ^ (last_sub & delta[i+1])))",
        "(advance & (CO ? sub[i] : r[i])) | (stay & (CO ? moved[i+1] : r[i+1]))",
    ]
    import re

    for i in range(7):
        v = expr[form if mask >> i & 1 else mode].replace("[i]", f"[{i}]").replace("[i+1]", f"[{i+1}]")
        s += f"        SR[{i+9}] <= {v};\n"
    for x in ["moved", "step_r", "changes", "base_r", "sub"]:
        if len(re.findall(r"\b" + x + r"\b", s)) == 1:
            s = "".join(line for line in s.splitlines(keepends=True) if "] " + x + " =" not in line)
    return s + "    end\nendmodule\n"


def generate():
    r = Random(681)
    for _ in range(358):
        k = tuple(
            r.choice(q)
            for q in (
                [3, 3, 4, 4, 5],
                [2, 3, 3, 4, 5],
                range(256),
                range(6),
                range(4),
                [0, 0, 1],
                range(6),
                [127, 127, 127, 127, 15, 7, 3, 31, 63, 85],
                range(3),
            )
        )
        yield k, build(*k)
