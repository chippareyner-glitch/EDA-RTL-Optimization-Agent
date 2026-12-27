from explore import GOLD, sweep, product, run_map, BASE
import explore
from concurrent.futures import ThreadPoolExecutor
import json


def block(parts, ctrl, hold, mask):
    header = (GOLD / "case2/rtl.v").read_text().split("    localparam")[0]
    rnd = [
        "m1 ? ((r | s) & (m0 ^ sign_i)) : (r & (m2 | (~m0 & (s | x[0]))))",
        "(r & (m2 | (~m1 & ~m0 & (s | x[0])))) | (m1 & (r | s) & (m0 ^ sign_i))",
        "m2 ? r : (m1 ? ((r | s) & (m0 ^ sign_i)) : (r & ~m0 & (s | x[0])))",
    ][ctrl]
    v = header + f"""    wire [DAT_WIDTH-1:0] x = abs_value_i;
    wire r = round_sticky_bits_i[1], s = round_sticky_bits_i[0];
    wire m0 = rnd_mode_i[0], m1 = rnd_mode_i[1], m2 = rnd_mode_i[2];
    wire illegal = m2 & (m1 | m0);
    wire up = {rnd};
    wire [DAT_WIDTH-1:0] y;
    if (DAT_WIDTH == 24) begin : split
"""
    lo = 0
    for i, w in enumerate(parts):
        hi = lo + w - 1
        ka = "(* keep *) " if hold & 1 else ""
        kb = "(* keep *) " if hold & 2 else ""
        if hi < 23:
            v += f"        {ka}wire g{i} = &x[{hi}:{lo}];\n"
        ena = "up" + "".join(f" & g{t}" for t in range(i))
        if not i:
            kb = ""
        v += f"        {kb}wire c{i} = {ena};\n"
        add = [f"(illegal ? 1'bx : c{i})", f"c{i}"][mask]
        v += f"        assign y[{hi}:{lo}] = x[{hi}:{lo}] + {add};\n"
        lo = hi + 1
    assert lo == 24
    final = "illegal ? {DAT_WIDTH{1'bx}} : y" if mask else "y"
    return v + f"""    end else begin : other_width
        assign y = x + (illegal ? 1'bx : up);
    end
    assign abs_rounded_o = {final};
    assign exact_zero_o = ~|{{x, r, s}};
    assign sign_o = (exact_zero_o & effective_subtraction_i) ? (rnd_mode_i == 3'b010) : sign_i;
endmodule
"""


if __name__ == "__main__":
    groups = (
        [(i, 24 - i) for i in range(8, 17)]
        + [(i, j, 24 - i - j) for i in range(8, 14) for j in range(6, 10) if i + j <= 21]
        + [(8, 7, 5, 4), (8, 6, 6, 4), (9, 6, 5, 4), (7, 7, 6, 4), (24,)]
    )
    sweep(
        2,
        "roundx",
        [
            ("_".join(map(str, a[0] + a[1:])), block(*a))
            for a in product(groups, [0, 1, 2], [0, 2, 3], [0])
        ],
    )
    folder = explore.WORK / "roundx"

    def alt(row):
        return *run_map(2, (folder / (row[3] + ".v")).read_text(), alternate=True), row[3]

    rows = [json.loads(line) for line in (folder / "results.jsonl").read_text().splitlines()]
    with ThreadPoolExecutor(8) as pool, (folder / "alt.jsonl").open("w") as log:
        for row in pool.map(alt, [r for r in rows if r[1] < 92.036]):
            print(json.dumps(row), file=log, flush=True)
