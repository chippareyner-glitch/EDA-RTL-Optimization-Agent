"""Search the small remaining carry and rest-control neighborhood."""

from random import Random
from reduce8 import build as base, GUARD as BOUND

GUARD = BOUND + " 最低两级必须在零余数和未知除数时确定地产生零进位。"

CASE = 8
HYPOTHESIS = (
    "余数下界和上界确立后，空闲时 CO 必为零。尝试消去商位的冗余选通，并改变最低六位的进位原语。"
)
WIN = "控制使能只在归纳证明覆盖的状态上合并，保留复位时的强制清零。"
MISS = "删除更多保持门控或更改中段进位没有超过已证明方案，保留原来写回。"


def build(carry, top, guard, mode, keep, swap):
    s = base(2, 3, keep, 2, 1, 0, top, 0, 0)
    s = s.replace(
        "t < 3 ? (g[t] | (p[t] & carry[t])) : (delta[t] ? r[t] : NEG_DIVISOR[t])",
        f"""((8'd{carry} >> t) & 1) ?
                (g[t] | (p[t] & carry[t])) : (delta[t] ? r[t] : NEG_DIVISOR[t])""",
    )
    if guard & 1:
        s = s.replace("(advance & CO)", "(~rst & ~last & CO)")
    if guard & 2:
        s = s.replace("(last & CO & ~rst)", "(finish & CO)")
    if guard & 4:
        s = s.replace("r[7] & ~(finish & CO)", "r[7] & ~CO")
    if guard & 8:
        s = s.replace("hold_q = hold | finish", "hold_q = ~rst & ~(initiate | advance)")
    if mode:
        t = "({7{use_sub}} & sub) | ({7{~use_sub}} & r[6:0])"
        e = [
            "",
            "r[6:0] ^ ({7{CO}} & delta[6:0])",
            "use_sub ? sub : r[6:0]",
            "(sub | {7{~CO}}) & (r[6:0] | {7{CO}})",
        ][mode]
        s = s.replace(t, e)
    if swap:
        s = s.replace("gh | (ph & gl)", "(ph & gl) | gh")
    return s


def generate():
    for mask in range(0, 64, 4):
        for g in [0, 1, 4, 5]:
            k = (mask | 3, 200, g, 0, 39, 0)
            yield k, build(*k)
    r = Random(138)
    for _ in range(160):
        k = tuple(
            r.choice(v)
            for v in (
                [7, 7, 7, 15, 31, r.randrange(64) | 3],
                [200, 200, 200, 128, 208, r.randrange(32) * 8],
                range(16),
                [0, 0, 0, 1, 2, 3],
                [39, 39, 39, 47, 7, 38, 37, 35],
                range(2),
            )
        )
        yield k, build(*k)
