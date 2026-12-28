"""Push the active-cycle test into the two carry generators."""

from random import Random
from run10 import parent

CASE = 8
HYPOTHESIS = "把试减门控并入高低段进位生成网络，消去进位后到余数选择的一层逻辑。"
GUARD = "复位优先，保持或装载时禁止试减。商只在 advance 和 finish 采样判定，末拍不可提前停止。"
WIN = "在选择信号的上游并入活动条件，复测高低组位宽。"
MISS = "把活动信号分别放进两段会增加扇出或破坏共享，改试整段写回。"


def build(cut, dual, gate, attr, prop, select):
    s = parent(8)
    a, b = s.index("    (* keep *) wire gl"), s.index("    (* keep *) wire stay")
    gen = lambda i: f"g[{i}]"
    active = ["(advance | finish)", "(~rst & start_cnt)", "start_cnt", "~(hold | initiate | rst)"][
        gate
    ]
    lines = ""
    for i, (k, v) in enumerate(
        [
            ("active", active),
            ("gl", f"carry[{cut}]" + (" & active" if dual == 0 else "")),
            ("gh", None),
            ("ph", f"(&p[7:{cut}])" + (" & active" if dual == 1 else "")),
            ("CO", ["gh | (ph & gl)", "(gh | ph) & (gh | gl)", "ph ? (gl | gh) : gh"][select]),
        ]
    ):
        if k == "gh":
            v = gen(cut)
            if dual == 2:
                v = f"(active & {v})"
            for j in range(cut + 1, 8):
                g = gen(j) if dual != 2 else f"(active & {gen(j)})"
                v = f"({g} | (p[{j}] & {v}))"
            if dual != 2:
                v = f"active & {v}"
        if k == "gl" and dual == 2:
            v += " & active"
        keep = "(* keep *) " if attr >> i & 1 else ""
        lines += f"    {keep}wire {k} = {v};\n"
    return (s[:a] + lines + "    wire use_sub = CO;\n" + s[b:]).replace("t < 3 ?", f"t < {prop} ?")


def generate():
    rng = Random(108)
    for c in range(2, 6):
        for j in range(3):
            for a in range(4):
                for m in [30, 31, 14]:
                    p = (c, j, a, m, c, 0)
                    yield p, build(*p)
    for _ in range(144):
        p = (
            rng.choice([3, 3, 4, 5]),
            rng.randrange(3),
            rng.randrange(4),
            rng.randrange(32),
            rng.choice([3, 4, 5, 8]),
            rng.randrange(3),
        )
        yield p, build(*p)
