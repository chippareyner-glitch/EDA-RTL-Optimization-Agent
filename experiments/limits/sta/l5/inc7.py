"""Correct each pipeline slice with two carry taps rather than a uniform increment."""

from random import Random
from segments7 import build as segments

CASE = 7


def build(sizes, w, skip, a, b, style, hold, split):
    s = segments(sizes, w, skip, 6)
    for j, n in enumerate(sizes[1:], 1):
        start = s.index(
            "            (* keep *) wire [",
            s.index("wire [" + str(n) + ":0] corrected;", s.index(f"begin : chunk{j}")),
        )
        end = s.index("            always @(posedge clk) begin", start)
        p = []
        for i in range(n + int(j == len(sizes) - 1)):
            root = b if i > b else a if i > a else 0
            init = f"inc{root}" if root else "cin"
            expr = f"{init} & (&r2[{i-1}:{root}])" if i else init
            attr = ""
            if i in (a, b):
                if hold & 1:
                    attr = "(* keep *) "
                lo = root if split else 0
                prefix = f"(&r2[{i-1}:{lo}])"
                if hold & 2:
                    p.append(f"(* keep *) wire all{i} = {prefix};")
                    prefix = f"all{i}"
                expr = prefix + " & " + (init if split else "cin")
            p.append(f"{attr}wire inc{i} = {expr};")
        for i in range(n):
            e = f"r2[{i}] ^ inc{i}"
            if i + 1 not in (a, b, n) and style >> (int(i >= a) + int(i >= b)) & 1:
                e = f"(r2[{i}] | inc{i}) & ~inc{i+1}"
            p.append(f"assign corrected[{i}] = {e};")
        if j == len(sizes) - 1:
            p.append(f"assign corrected[{n}] = r2[{n}] | inc{n};")
        s = s[:start] + "".join("            " + x + "\n" for x in p) + s[end:]
    return s


def generate():
    rng = Random(741)
    for _ in range(138):
        k = tuple(
            rng.choice(opts)
            for opts in (
                [(16, 16, 16, 16), (16, 16, 16, 16), (17, 16, 16, 15), (19, 15, 15, 15), (22, 21, 21)],
                [3, 3, 3, 4],
                [0, 1, 1, 1, 2],
                [4, 5, 6, 7],
                [9, 10, 11, 12, 13],
                [0, 0, 0, 1, 3, 6, 7],
                [1, 2, 3],
                [0, 0, 1],
            )
        )
        yield k, build(*k)
    from nearby import neighbors

    center = ((16, 16, 16, 16), 3, 1, 6, 12, 7, 2, 0)
    sizes = [(17, 16, 16, 15), (18, 16, 15, 15), (19, 15, 15, 15), (20, 15, 15, 14)]
    for k in neighbors(
        center, (sizes, [4, 5], [0, 2], range(3, 9), range(9, 14), range(8), range(4), range(2)), 42, 7
    ):
        yield k, build(*k)
