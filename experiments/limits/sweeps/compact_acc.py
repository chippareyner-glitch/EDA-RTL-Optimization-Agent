from explore import product, sweep
from accel import make


def build(w, form, carry, mask, gate):
    s = make(4, 0, form, 1, 1)
    start = s.index("    wire [7:0] g")
    end = s.index("    wire [9:0] total")
    attr = "(* keep *) " if mask & 1 else ""
    pg = "(* keep *) " if mask & 2 else ""
    low = f"""    {attr}wire [{w}:0] lo = a[{w-1}:0] + b[{w-1}:0];
    wire [{8-w}:0] hi = a[7:{w}] + b[7:{w}] + lo[{w}];
    wire [7:0] low = {{hi[{7-w}:0],lo[{w-1}:0]}};
"""
    if carry == 0:
        low += f"    {pg}wire co = hi[{8-w}];\n"
    else:
        h = ["", "|", "^"][carry]
        low += f"""    wire [{8-w}:0] u = a[7:{w}] + b[7:{w}];
    {pg}wire prop = &(a[7:{w}] {h} b[7:{w}]);
    wire co = u[{8-w}] | (lo[{w}] & prop);
"""
    s = s[:start] + low + s[end:]
    if gate:
        s = s.replace(
            "phase <= {phase[0], go & ~phase[1]};",
            "phase <= {phase[0], ~phase[1] & ~valid_out | (valid_in & ~phase[1])};",
        )
    return s


if __name__ == "__main__":
    sweep(
        5,
        "compact_acc",
        [
            ("".join(map(str, a)), build(*a))
            for a in product([3, 4, 5, 6], [0, 1, 2], range(3), range(4), [0, 1])
        ],
    )
