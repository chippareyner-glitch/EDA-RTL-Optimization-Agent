"""Uneven carry taps for the 24-bit rounding increment."""

from random import Random
from round_odd import build as odd

CASE = 2


def build(taps, ctrl, low, seed, hold, style, inv):
    s = odd(12, ctrl, low, hold & 1, 0)
    a = s.index("wire hi =")
    b = s.index("    end else begin", a)
    body = []
    for i in range(1, 24):
        j = max([1] + [p for p in taps if p < i])
        k = "first" if j == 1 else f"c{j}"
        attr = ""
        if i == 1:
            f = "first"
        elif i in taps:
            pos = taps.index(i)
            attr = "(* keep *) " if hold & (2 << pos) else ""
            if seed == 1 or (seed == 2 and pos) or (seed == 3 and not pos):
                f = f"advance & (&x[{i-1}:0])"
            elif seed == 4 and pos:
                f = f"{k} & (&x[{i-1}:{j}])"
            else:
                f = f"first & (&x[{i-1}:1])"
        else:
            f = f"&{{x[{i-1}:{j}],{k}}}"
        if i in taps and inv:
            body.extend([f"{attr}wire nc{i} = ~({f});", f"wire c{i} = ~nc{i};"])
        else:
            body.append(f"{attr}wire c{i} = {f};")
    for i in range(1, 24):
        e = f"x[{i}] ^ c{i}"
        if i < 23 and i + 1 not in taps and style >> sum(i >= p for p in taps) & 1:
            e = f"(x[{i}] | c{i}) & ~c{i+1}"
        body.append(f"assign y[{i}] = {e};")
    return s[:a] + "\n        ".join(body) + "\n" + s[b:]


def generate():
    rng = Random(712)
    for i in range(2, 9):
        for j in range(10, 19):
            for ctrl in (0, 3):
                for seed in (0, 1):
                    k = ([i, j], ctrl, 0, seed, 6, 7, 0)
                    yield k, build(*k)
    for _ in range(560):
        taps = [rng.randrange(2, 7), rng.randrange(9, 16)]
        if rng.randrange(2):
            taps.append(rng.randrange(16, 21))
        k = (
            taps,
            rng.choice([0, 1, 2, 3, 3]),
            rng.choice([0, 0, 0, 2, 3]),
            rng.randrange(5),
            rng.choice([6, 7, 14, 15, 10, 12]),
            rng.choice([0, 7, 15, 15, 14, 6, 5]),
            rng.randrange(2),
        )
        yield k, build(*k)
