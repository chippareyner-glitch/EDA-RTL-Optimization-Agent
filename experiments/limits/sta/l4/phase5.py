"""Factor control decoding out of the carry chain for a four-sample accumulator."""

from random import Random
from masked import make

CASE = 5


def build(w, keep, prop, code, gate, source, early, ctrl):
    s = make(w, keep & 7, prop, 0, 0)
    kn = lambda n: "(* keep *) " if n & keep else ""
    # The stall is reachable only at phase zero. Outside it the old sum
    # is kept iff this is not the first byte.
    stall = "(valid_out & ~valid_in)"
    sel = ["more | ~go", f"more | {stall}", f"phase[0] | phase[1] | {stall}", "~(go & ~more)"][gate]
    go = ["~valid_out | valid_in", "valid_in | ~valid_out", "more | ~valid_out | valid_in"][ctrl]
    if code:
        # run=1 at counts 1,2,3. The low state bit distinguishes idle from
        # the result pulse when run=0. A stalled cycle leads to idle.
        order = [(0, 2, 3), (0, 1, 3), (1, 3, 2), (1, 0, 2), (2, 0, 1), (2, 3, 1)][code - 1]
        s = s.replace("output reg valid_out", "output wire valid_out")
        lead = """    reg run;
    assign valid_out = ~run & phase[0];
    wire more = run;
"""
        if gate == 2:
            sel = "run | (phase[0] & ~valid_in)"
        last = f"(phase == 2'd{order[2]})"
        # Values at unused addresses are immaterial after reset.
        next_codes = []
        for bit in range(2):
            ones = [order[j] for j, n in enumerate((*order[1:], 1)) if (n >> bit) & 1]
            if len(ones) == 2:
                x, y = ones
                if x ^ y in (1, 2):
                    i = 0 if x ^ y == 2 else 1
                    value = ("" if x >> i & 1 else "~") + f"phase[{i}]"
                else:
                    value = f"(phase != 2'd{next(t for t in order if t not in ones)})"
            elif len(ones) == 3:
                value = "1'b1"
            elif ones:
                value = f"(phase == 2'd{ones[0]})"
            else:
                value = "1'b0"
            init = "go" if order[0] >> bit & 1 else "1'b0"
            next_codes.append(f"phase[{bit}] <= run ? {value} : {init};")
        s = s.replace("valid_out <= 0;", "run <= 0;")
        s = s.replace(
            "phase <= {phase[0], go & ~phase[1]};\n            valid_out <= phase == 2'b10;",
            "\n            ".join(next_codes + [f"run <= run ? ~{last} : go;"]),
        )
    else:
        lead = "    wire more = |phase;\n"
    s = s[: s.index("    wire go")] + lead + f"""    {kn(8)}wire go = {go};
    {kn(16)}wire retain = {sel};
""" + s[s.index("    wire [9:0] prev") :]
    s = s.replace("{10{~load}}", "{10{retain}}")
    if source:
        s = s.replace(
            "    wire [9:0] prev", "    wire [7:0] raw = data_out[7:0];\n    wire [9:0] prev"
        )
        if source & 1:
            s = s.replace(f"pass_c = &(a[7:{w}] ", f"pass_c = &(raw[7:{w}] ").replace(
                f" b[7:{w}]);", f" data_in[7:{w}]);"
            )
        if source & 2:
            s = (
                s.replace(f"gen = a[7:{w}] + b[7:{w}]", f"gen = raw[7:{w}] + data_in[7:{w}]")
                .replace("co = gen[", "co = (more & gen[")
                .replace("] | (lo[", "]) | (lo[")
            )
    if early:
        # At most three bytes have been accumulated before this addition.
        # An overflow is possible only in an active phase.
        s = s.replace("prev[9] | (co & prev[8])", "prev[9] | (co & data_out[8])")
    return s


def generate():
    rng = Random(5351)
    for _ in range(600):
        k = tuple(
            rng.choice(ls)
            for ls in (
                [3, 4, 5, 5, 6, 6],
                range(32),
                [1, 1, 2],
                [0, 0, 0, 0, 0, 1, 2, 3, 4, 5, 6],
                range(4),
                [0, 0, 1, 2, 3],
                [0, 1],
                [0, 1, 2],
            )
        )
        yield k, build(*k)
