"""Share group propagation between block carries and the final bits of each group."""

from random import Random
from guard2 import build as guard

CASE = 2


def build(taps, ctrl, lsb, width, seed, mode, keep, sums, lead):
    s = guard(8, 15, ctrl, lsb, 0, 0, 0, 0, 0)
    a = s.index("        wire c1 = first;")
    b = s.index("    end else begin", a)
    lo = 0 if seed else 1
    prop = None
    start = 1
    terms = ["wire c1 = first;"]
    for j, stop in enumerate(taps + [24]):
        k = lambda i: "(* keep *) " if keep >> i & 1 else ""
        for i in range(start + 1, min(stop, 24)):
            rhs = f"&{{x[{i-1}:{start}],c{start}}}"
            if width and i - start >= width:
                cut = start + width - 1
                rhs = f"(&x[{i-1}:{cut}]) & c{cut}"
            if lead and i == stop - 1:
                rhs = f"c{start} & (&x[{i-1}:{start}])"
            terms.append(f"wire c{i} = {rhs};")
        if stop == 24:
            break
        p = f"(&x[{stop-1}:{lo}])"
        terms.append(f"{k(0)}wire local{j} = {p};")
        if j == 0:
            prefix = f"local{j}"
        elif mode == 0:
            prefix = f"local{j} & {prop}"
        elif mode == 1:
            prefix = f"{prop} & local{j}"
        elif mode == 2:
            prefix = " & ".join(f"local{u}" for u in range(j + 1))
        else:
            prefix = f"local{j} & (&x[{start-1}:{int(not seed)}])"
        terms.append(f"{k(1)}wire all{j} = {prefix};")
        prop = f"all{j}"
        initial = "advance" if seed else "first"
        if seed == 2 and j > 0:
            initial = f"c{start}"
            prefix = f"local{j}"
        else:
            prefix = prop
        terms.append(f"{k(2)}wire c{stop} = {initial} & {prefix};")
        start = lo = stop
    for i in range(1, 24):
        e = f"x[{i}] ^ c{i}"
        if i < 23 and i + 1 not in taps and sums >> sum(i >= t for t in taps) & 1:
            e = f"(x[{i}] | c{i}) & ~c{i+1}"
        terms.append(f"assign y[{i}] = {e};")
    return s[:a] + "".join("        " + e + "\n" for e in terms) + s[b:]


def generate():
    rng = Random(620)
    for a in range(5, 11):
        for b in range(13, 20):
            for keep in [1, 2, 3, 6]:
                k = ([a, b], 0, 0, 0, 0, 1, keep, 0, 0)
                yield k, build(*k)
    for _ in range(526):
        t = [rng.choice([6, 7, 8, 8, 9, 10]), rng.choice([14, 15, 16, 17, 18])]
        if rng.randrange(3) == 0:
            t = [rng.randrange(4, 8), rng.randrange(10, 14), rng.randrange(16, 21)]
        k = (t,) + tuple(
            rng.choice(q)
            for q in (
                [0, 0, 0, 2, 5],
                range(4),
                [0, 0, 0, 3, 4, 5],
                [0, 0, 0, 1, 2],
                range(4),
                range(1, 8),
                [0, 0, 0, 1, 2, 3, 7, 15],
                range(2),
            )
        )
        yield k, build(*k)
