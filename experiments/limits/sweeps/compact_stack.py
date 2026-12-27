from lifo import lifo
from explore import product, sweep


def make(enc, method, clear, store, reduce):
    v = lifo(1, 0, clear, 0, 0)
    if enc == 1:
        # One-hot pointer with FULL suppressed at reset.
        v = v.replace("({pos[2:0],1'b1} & ~pos)", "pos").replace("~pos[0];", "pos[0];")
        v = v.replace("full_now = pos[3];", "full_now = FULL & ~pos[0];")
        new = """                pos[0] <= RW ? (pos[0] | pos[1]) : (pos[0] & full_now);
                pos[1] <= RW ? pos[2] : pos[0];
                pos[2] <= RW ? pos[3] : pos[1];
                pos[3] <= RW ? full_now : pos[2];
                FULL <= RW ? (pos[0] & full_now) : (pos[3] | full_now);
"""
        v = v.replace("pos <= 0;", "pos <= 4'b0001;")
    else:
        if reduce:
            v = v.replace(
                "reg [3:0] pos;", "reg [2:0] levels;\n    wire [3:0] pos = {FULL & levels[0],levels};"
            )
            v = v.replace("pos <= 0;", "levels <= 0;")
        dest = "levels" if reduce else "pos"
        new = f"""                {dest}[0] <= RW ? pos[1] : (pos[0] | ~full_now);
                {dest}[1] <= RW ? pos[2] : pos[0];
                {dest}[2] <= RW ? full_now : pos[1];
"""
        if not reduce:
            new += "                pos[3] <= RW ? (EMPTY & full_now) : pos[2];\n"
        new += "                FULL <= RW ? (EMPTY & full_now) : pos[2];\n"
    start = v.index("                if (push)")
    end = v.index("                read_valid", start)
    v = v[:start] + new + v[end:]
    v = v.replace("    wire push = ~RW & ~full_now;\n", "")
    if clear and store:
        v = v.replace(
            "if (EN && Rst) slot0 <= 0;\n        else if (write_en && select_slot[0]) slot0 <= dataIn;",
            "if (EN && (Rst || (~RW && EMPTY))) slot0 <= dataIn & {4{~Rst}};",
        )
    if method == 1:
        for i in range(4):
            v = v.replace(
                f"if (write_en && select_slot[{i}]) slot{i} <= dataIn;",
                f"slot{i} <= (write_en && select_slot[{i}]) ? dataIn : slot{i};",
            )
    if method == 2:
        v = v.replace("wire write_en", "(* keep *) wire write_en")
    if method == 3:
        v = v.replace("wire [3:0] select_slot", "(* keep *) wire [3:0] select_slot")
    return v


if __name__ == "__main__":
    sweep(
        6,
        "compact",
        [
            ("".join(map(str, a)), make(*a))
            for a in product(range(2), range(4), range(2), range(2), range(2))
        ],
    )
