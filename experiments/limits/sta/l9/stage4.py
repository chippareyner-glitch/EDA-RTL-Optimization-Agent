"""Share the strict compare decision across differently loaded divisor bits."""

from run9 import parent
from random import Random

CASE = 4
HYPOTHESIS = (
    "将比较器在不等位可取任一等价输入的经验迁移到除法。除数跨九级共享，逐级调整低位比较器的选择输入。"
)
GUARD = "比较仍从零进位起步，只在严格大于时选择差。相等、除零和九位试减的高位判定不可改动。"
WIN = "当除数跨级共享时，分散比较器扇出可能比统一选用同一输入更好。"
MISS = "保持逐级原比较，比较器输入极性的收益不能直接外推到除法器。"


def build(picks, flip, keeper):
    prefix, *stages = parent(4).split("    begin : stage")
    assert len(stages) == 9
    out = prefix
    for j, s in enumerate(stages):
        c = picks[j]
        if c:
            e = f"((5'd{c} >> i) & 1) ? bn[i] : x[i]"
            s = s.replace("(x[i] ^ B[i]) ? x[i] : d[i]", f"(x[i] ^ B[i]) ? ({e}) : d[i]")
        if flip >> j & 1:
            s = s.replace("wire ph = &p[7:5];", "wire ph = ~|(x[7:5] ^ B[7:5]);")
        if keeper >> j & 1:
            s = s.replace("(* keep *) wire take =", "wire take =")
        out += "    begin : stage" + s
    return out


def generate():
    for mask in range(1, 32):
        k = ([mask] * 9, 0, 0)
        yield k, build(*k)
    r = Random(974)
    for _ in range(148):
        picks = [r.choice([0, 0, 0, 0, 1, 2, 4, 8, 16, 31, r.randrange(32)]) for _ in range(9)]
        k = (
            picks,
            r.choice([0, 0, 0, 0, r.randrange(512)]),
            r.choice([0, 0, 0, 0, 1, 256, r.randrange(512)]),
        )
        yield k, build(*k)
