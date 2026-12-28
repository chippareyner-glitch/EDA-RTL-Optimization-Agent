"""Share lower zero detection across the four conditional negations."""

from random import Random
from run6 import parent

CASE = 8


def build(raw, split, cut, style, mask):
    s = parent(8)
    a = s.index("            conditional_neg[1]")
    b = s.index("        end\n    endfunction", a)
    body = ""
    for j in range(1, 8):
        if raw >> j & 1:
            term = f"(enable & (|value[{j-1}:0]))"
        elif split and j > split:
            p = f"(|value[{split-1}:0])"
            q = f"(|value[{j-1}:{split}])"
            term = [
                f"(enable & ({p} | {q}))",
                f"((enable & {p}) | (enable & {q}))",
                f"((enable & {p}) | (|({{{j-split}{{enable}}}} & value[{j-1}:{split}])))",
            ][style]
        else:
            term = f"(|({{{j}{{enable}}}} & value[{j-1}:0]))"
        body += f"            conditional_neg[{j}] = value[{j}] ^ {term};\n"
    s = s[:a] + body + s[b:]
    s = s.replace("t < 3 ?", f"t < {cut} ?")
    if mask & 1:
        s = s.replace("(advance | finish) & CO", "start_cnt & CO")
    if mask & 2:
        s = s.replace("wire CO =", "(* keep *) wire CO =")
    if mask & 4:
        s = s.replace("wire [7:0] sub =", "(* keep *) wire [7:0] sub =")
    return s


def generate():
    for raw in range(0, 256, 4):
        k = (raw, 0, 3, 0, 0)
        yield k, build(*k)
    rng = Random(658)
    for _ in range(320):
        k = tuple(
            rng.choice(p)
            for p in (
                [0, 0, 0, 252, 252, rng.randrange(256)],
                range(2, 6),
                [2, 3, 3, 3, 4, 5],
                range(3),
                [0, 0, 0, 0, 0, 1, 2, 4, rng.randrange(8)],
            )
        )
        yield k, build(*k)
