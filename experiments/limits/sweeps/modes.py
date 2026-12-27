from round_prefix import prefix
from explore import product, sweep
from extra_screen import remap


def mode(parts, control, hold, sign):
    v = prefix(parts, 0, hold, 0, 0)
    expr = [
        "m2 ? r : m1 ? ((r | s) & (m0 ^ sign_i)) : (r & ~m0 & (s | x[0]))",
        "(m1 & (r | s) & (m0 ^ sign_i)) | (r & (m2 | (~m0 & ~m1 & (s | x[0]))))",
        "(r & (m2 | (even_mode & (s | x[0])))) | ((r | s) & (sign_i ? rdn : rup))",
        "r & (m2 | (even_mode & (s | x[0]))) | (direct & (r | s))",
        "r ? (direct | m2 | (even_mode & (s | x[0]))) : (direct & s)",
        "m1 ? ((r | s) & (m0 ^ sign_i)) : r & (m2 | (~m0 & (s | x[0])))",
        "r ? (m1 ? (m0 ^ sign_i) : (m2 | (~m0 & (s | x[0])))) : (direct & s)",
        "m1 ? ((r | s) & (m0 ^ sign_i)) : (m2 ? r : r & ~m0 & (s | x[0]))",
    ][control]
    v = v[: v.index("    wire up =")] + f"""    wire even_mode = ~m1 & ~m0;
    wire rdn = (rnd_mode_i == 3'b010);
    wire rup = m0 & m1;
    wire direct = m1 & (m0 ^ sign_i);
    wire up = {expr};
""" + v[v.index("    wire [DAT_WIDTH-1:0] y;") :]
    if sign:
        v = v.replace(
            "assign sign_o = (exact_zero_o & effective_subtraction_i) ? (rnd_mode_i == 3'b010) : sign_i;",
            "assign sign_o = sign_i ^ (exact_zero_o & effective_subtraction_i & (rdn ^ sign_i));",
        )
    return v


if __name__ == "__main__":
    groups = [
        (9, 15),
        (10, 14),
        (11, 13),
        (12, 12),
        (11, 7, 6),
        (10, 8, 6),
        (10, 7, 7),
        (9, 8, 7),
        (9, 6, 5, 4),
        (12, 6, 6),
    ]
    sweep(
        2,
        "modes",
        [
            ("_".join(map(str, a[0] + a[1:])), mode(*a))
            for a in product(groups, range(8), [1, 3], range(2))
        ],
    )
    remap("modes", 2, 0.69)
