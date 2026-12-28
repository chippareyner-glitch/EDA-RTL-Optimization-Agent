"""Bound the successful remainder independently of the sign mode."""

from random import Random
from run10 import parent

CASE = 8
HYPOTHESIS = "活动拍余数小于两倍非零除数，成功试减后余数同时小于 D 且不超过 255−D，可删除差值最高位。"
GUARD = "必须证明状态界可归纳。零除数始终无进位，复位后未知除数时只允许零余数。停顿中保留原结果。"
WIN = "将余数上界加入归纳结论，复核零除、复位、装载与背压，按可达状态裁去差值最高位。"
MISS = "最高位消除后仍需独立的商位比较，后续应联合低位进位与写回。"


def build(cut, span, keep, style, sel, active):
    s = parent(8)
    a = s.index("    (* keep *) wire gl")
    b = s.index("    always @(posedge clk)", a)
    k = lambda i: "(* keep *) " if keep >> i & 1 else ""
    gh = f"g[{cut}]"
    for j in range(cut + 1, 8):
        gh = f"g[{j}] | (p[{j}] & ({gh}))"
    cond = ["(advance | finish) & CO", "CO", "start_cnt & CO", "~hold & CO"][active]
    msb = ["r[7] & ~use_sub", "r[7] & (hold | ~CO)", "r[7] & ~(finish & CO)", "r[7] & ~CO"][sel]
    lo = [
        "({7{use_sub}} & sub) | ({7{~use_sub}} & r[6:0])",
        "r[6:0] ^ ({7{use_sub}} & delta[6:0])",
        "use_sub ? sub : r[6:0]",
        "(sub | {7{~use_sub}}) & (r[6:0] | {7{use_sub}})",
    ][style]
    body = f"""    {k(0)}wire gl = carry[{cut}];
    {k(1)}wire gh = {gh};
    {k(2)}wire ph = &p[7:{cut}];
    {k(3)}wire CO = gh | (ph & gl);
    {k(4)}wire use_sub = {cond};
    {k(5)}wire stay = hold | finish;
    // r < 2*D for a nonzero divisor. On a successful subtraction
    // r-D is at most min(D-1,255-D) <= 127. D=0 never carries.
    wire [6:0] sub = r[6:0] ^ delta[6:0];
    wire [7:0] next_r;
    assign next_r[6:0] = {lo};
    assign next_r[7] = {msb};
"""
    return (s[:a] + body + s[b:]).replace("t < 3 ?", f"t < {span} ?")


def generate():
    rng = Random(128)
    for cut in [3, 4, 5]:
        for style in range(4):
            for sel in range(4):
                for active in [0, 1]:
                    p = (cut, cut, 47, style, sel, active)
                    yield p, build(*p)
    for _ in range(226):
        p = tuple(
            rng.choice(v)
            for v in (
                [2, 3, 3, 3, 4, 4, 5],
                [2, 3, 3, 3, 4, 5, 6],
                [47, 47, 47, 39, 63, rng.randrange(64)],
                range(4),
                range(4),
                range(4),
            )
        )
        yield p, build(*p)
