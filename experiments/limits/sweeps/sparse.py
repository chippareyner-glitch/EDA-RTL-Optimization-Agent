from round_prefix import prefix
from explore import product, sweep, WORK
from extra_screen import remap


def sparse(parts, ctrl, keep, mix):
    v = prefix(parts, ctrl, 0, 0, 0)
    start = v.index("        wire g0")
    end = v.index("    end else begin", start)
    s = ""
    lo = 0
    for j, w in enumerate(parts):
        hi = lo + w - 1
        if j:
            a = "(* keep *) " if keep & (1 << (j - 1)) else ""
            b = "(* keep *) " if keep & (1 << (j + 2)) else ""
            s += f"        {a}wire p{j} = &x[{lo-1}:0];\n"
            s += f"        {b}wire c{j} = up & p{j};\n"
        c = f"c{j}" if j else "up"
        if mix >> j & 1:
            for i in range(lo, hi + 1):
                e = f"{c} & (&x[{i-1}:{lo}])" if i > lo else c
                s += f"        assign y[{i}] = x[{i}] ^ ({e});\n"
        else:
            s += f"        assign y[{hi}:{lo}] = x[{hi}:{lo}] + {c};\n"
        lo += w
    return v[:start] + s + v[end:]


if __name__ == "__main__":
    choices = [
        (11, 7, 6),
        (12, 6, 6),
        (10, 8, 6),
        (8, 8, 8),
        (9, 7, 8),
        (9, 8, 7),
        (9, 6, 5, 4),
        (8, 7, 5, 4),
        (8, 6, 6, 4),
        (10, 6, 5, 3),
        (10, 7, 7),
        (11, 6, 7),
        (12, 7, 5),
    ]
    sweep(
        2,
        "sparse",
        [
            ("_".join(map(str, a[0] + a[1:])), sparse(*a))
            for a in product(choices, [0], [1, 2, 3, 8, 16, 24, 9, 18, 27], [0, 1, 6, 7])
        ],
    )
    remap("sparse", 2, 0.699)
