from rounding import block
from explore import product, sweep
import re


def prefix(parts, ctrl, hold, alg, inv):
    v = block(parts, ctrl, hold, 1)
    if alg != 0:
        lo = 0
        for g, w in enumerate(parts):
            hi = lo + w - 1
            s = ""
            for i in range(lo, hi + 1):
                k = f"c{g}"
                if i > lo:
                    k = [
                        None,
                        f"c{g} & (&x[{i-1}:{lo}])",
                        f"(&x[{i-1}:{lo}]) & c{g}",
                        f"(&{{x[{i-1}:{lo}], c{g}}})",
                    ][alg]
                s += f"        assign y[{i}] = x[{i}] ^ ({k});\n"
            v = re.sub(rf"        assign y\[{hi}:{lo}\] = .*?;\n", s, v)
            lo += w
    if inv == 0:
        v = v.replace(
            "assign abs_rounded_o = illegal ? {DAT_WIDTH{1'bx}} : y;",
            """// Illegal rounding modes poison every result bit.
    wire mode_mask = illegal ? 1'bx : 1'b0;
    assign abs_rounded_o = y ^ {DAT_WIDTH{mode_mask}};""",
        )
    elif inv == 1:
        v = v.replace(
            "assign abs_rounded_o = illegal ? {DAT_WIDTH{1'bx}} : y;",
            """wire valid = illegal ? 1'bx : 1'b1;
    assign abs_rounded_o = y + {{(DAT_WIDTH-1){1'b0}}, ~valid};""",
        )
    return v


if __name__ == "__main__":
    groups = [
        (8, 7, 5, 4),
        (8, 6, 6, 4),
        (11, 7, 6),
        (10, 7, 7),
        (10, 6, 5, 3),
        (12, 6, 6),
        (9, 6, 5, 4),
        (12, 12),
        (13, 11),
        (8, 8, 8),
        (9, 8, 7),
        (10, 8, 6),
        (12, 7, 5),
        (9, 6, 9),
        (11, 6, 7),
    ]
    sweep(
        2,
        "prefix",
        [
            ("_".join(map(str, a[0] + a[1:])), prefix(*a))
            for a in product(groups, [0, 2], [0, 1, 2, 3], [0, 1, 3], [0])
        ],
    )
