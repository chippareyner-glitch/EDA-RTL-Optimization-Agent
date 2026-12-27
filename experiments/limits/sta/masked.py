"""Accumulator with independently gated operands and a once-set top bit."""

from itertools import product
from accel import make as prev


def make(w, k, prop, form, phase):
    s = prev(w, 0, 1, 1, 1)
    a = s.index("    wire [7:0] a")
    b = s.index("    always")
    guard = "~load" if form == 0 else "more | ~go"
    keep = lambda n: "(* keep *) " if k & n else ""
    v = f"""    wire [9:0] prev = data_out & {{10{{{guard}}}}};
    wire [7:0] a = prev[7:0], b = data_in & {{8{{go}}}};
    {keep(1)}wire [{w}:0] lo = a[{w - 1}:0] + b[{w - 1}:0];
    wire [{8 - w}:0] high = a[7:{w}] + b[7:{w}] + lo[{w}];
    wire [7:0] low = {{high[{7 - w}:0], lo[{w - 1}:0]}};
"""
    if prop:
        op = ["", "|", "^"][prop]
        v += f"""    {keep(2)}wire [{8 - w}:0] gen = a[7:{w}] + b[7:{w}];
    {keep(4)}wire pass_c = &(a[7:{w}] {op} b[7:{w}]);
    wire co = gen[{8 - w}] | (lo[{w}] & pass_c);
"""
    else:
        v += f"""    wire co = high[{8 - w}];
"""
    v += """    wire [9:0] total = {prev[9] | (co & prev[8]), prev[8] ^ co, low};
"""
    s = s[:a] + v + s[b:]
    s = (
        s[: s.index("            data_out <= (total")]
        + "            data_out <= total;\n        end\n    end\nendmodule\n"
    )
    if phase:
        s = s.replace("phase <= {phase[0], go & ~phase[1]};", "if (go) phase <= {phase[0], ~phase[1]};")
    return s


def generate(i):
    assert i == 5
    for a in product([2, 3, 4, 5, 6], [0, 1, 5, 7], [0, 1, 2], [0, 1], [0, 1]):
        if a[2] == 0 and a[1] > 1:
            continue
        yield "masked-" + "".join(map(str, a)), make(*a)
