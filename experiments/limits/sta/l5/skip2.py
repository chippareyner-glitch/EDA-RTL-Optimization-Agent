"""Factor propagation for the rounding increment independently of the input carry."""

from random import Random
from bypass2 import build as bypass

CASE = 2


def build(a, b, ctrl, lsb, mask, join, flip, segment, style, zero):
    s = bypass(a, b, ctrl, 3, lsb, mask, join, flip)
    if segment:
        # Express the second propagation using the existing first term and
        # just the bits above it. Preserve the polarity at each tap.
        root = 0 if join == 1 else 1
        old = f"&x[{b-1}:{root}]"
        prefix = ("~" if flip else "") + f"prop{a}"
        right = f"(&x[{b-1}:{a}])"
        new = f"({prefix} & {right})" if segment == 1 else f"({right} & {prefix})"
        s = s.replace(old, new)
    for i in range(1, 23):
        group = int(i >= a) + int(i >= b)
        if (style >> group) & 1:
            s = s.replace(f"(x[{i}] | c{i}) & ~c{i+1}", f"x[{i}] ^ c{i}")
    if zero:
        # If any carry into bit i>0 is set, x already contains a one.
        # Thus x[i] | c[i] can replace x[i] inside the zero reduction.
        terms = ["r", "s", "x[0]"]
        for i in range(1, 24):
            terms.append(f"(x[{i}] | c{i})" if i < zero else f"x[{i}]")
        stmt = "assign exact_zero_o = ~|{x, r, s};"
        s = s.replace("    " + stmt + "\n", "")
        mark = "    end else begin : other_width"
        s = s.replace(
            mark,
            "        assign exact_zero_o = ~|{"
            + ", ".join(terms)
            + "};\n"
            + mark
            + "\n        "
            + stmt,
        )
    return s


def generate():
    rng = Random(509)
    for a in range(5, 11):
        for b in range(13, 21):
            for ctrl in (0, 3):
                for mask in (2, 3):
                    k = (a, b, ctrl, 1, mask, 0, 0, 0, 0, 0)
                    yield k, build(*k)
    for _ in range(460):
        k = tuple(
            rng.choice(options)
            for options in (
                [6, 7, 8, 8, 9, 10],
                [14, 15, 16, 17, 18, 18, 19],
                [0, 1, 2, 3, 3],
                [0, 1, 1, 1, 2, 3],
                [1, 2, 2, 3],
                [0, 0, 0, 1],
                [0, 0, 1],
                [0, 1, 1, 2],
                [0, 0, 0, 1, 2, 4, 6, 7],
                [0, 0, 0, 0, 4, 6, 9, 13, 24],
            )
        )
        yield k, build(*k)
