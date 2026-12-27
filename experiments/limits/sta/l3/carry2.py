"""Expose alternating carry polarity and multi-bit carry taps for the rounding increment."""

from random import Random
from itertools import product
from round_odd import build as odd

CASE = 2


def build(w, offset, ctrl, group, invert, style, hold):
    s = odd(12, ctrl, 0, hold & 1, 0)
    a = s.index("wire hi =")
    b = s.index("    end else begin", a)
    core = []
    for bit in range(1, 24):
        root = bit - (bit - offset) % w
        root = max(1, root)
        if bit == 1:
            e = "first"
        else:
            if bit == root:
                r = max(1, root - w)
                if group == 0:
                    r = 1
                k = "first" if r == 1 else f"c{r}"
                e = f"{k} & (&x[{bit-1}:{r}])"
                if group == 2:
                    e = f"advance & (&x[{bit-1}:0])"
            else:
                k = "first" if root == 1 else f"c{root}"
                e = f"&{{x[{bit-1}:{root}],{k}}}"
        attr = "(* keep *) " if (bit == root and hold & 2 or bit != root and hold & 4) else ""
        if bit == 1:
            attr = ""
        if invert and bit != root:
            core.append(f"{attr}wire n{bit} = ~({e});")
            core.append(f"wire c{bit} = ~n{bit};")
        else:
            core.append(f"{attr}wire c{bit} = {e};")
    for bit in range(1, 24):
        v = f"x[{bit}] ^ c{bit}"
        if bit < 23 and style and (bit + 1 - offset) % w:
            if style == 1:
                v = f"(x[{bit}] | c{bit}) & ~c{bit+1}"
            else:
                v = f"~(~x[{bit}] & ~c{bit}) & ~c{bit+1}"
        core.append(f"assign y[{bit}] = {v};")
    return s[:a] + "\n        ".join(core) + "\n" + s[b:]


def generate():
    pool = list(
        product(
            [3, 4, 5, 6, 7, 8, 10, 12], [1, 2, 3, 4], [0, 3], [0, 1, 2], [0, 1], [0, 1], [2, 3, 6, 7]
        )
    )
    for k in Random(18).sample(pool, 480):
        yield k, build(*k)
