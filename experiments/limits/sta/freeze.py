"""Build the six portfolios without needing any prior sweep output."""

from pathlib import Path
import sys, argparse
from mapsta import HERE, ROOT

sys.path.insert(0, str(HERE / "sweeps"))
from finalists import clean
from split_shift import build as shifter
from round_odd import build as rounder
from ptr_logic import build as pointer
from sub_groups import build
from toggle import build as delta
from div_low import build as compare
from masked import make
from neg_chain import radix
from parallel_sum import parallel
from sparse import sparse
from compact_acc import build as compact
from abc_area import sub_iter, acc_iter
from mux_add import make as chunks


def portfolios():
    dense = [
        shifter((1, 0, 2), 0, (1, 2, 0, 3), 2, 7, 0, 48, 0),
        rounder(12, 3, 0, 3, 0),
        build(4, 40, 1, 3, 0),
        compare(4, 0, 2, 0),
        make(6, 5, 1, 0, 0),
        pointer((1, 2, 3), 3, 0, 0, 2, 0),
        (HERE / "area/case7.v").read_text(),
        radix(5, 1, 0, 3, 0),
    ]
    floor = dense.copy()
    floor[2] = build(4, 40, 1, 0, 4)
    floor[3] = delta(5, 0, 1, 0, 511)
    focus = floor.copy()
    focus[6] = chunks((28, 18, 18), 5, 3, 0, 1)
    focus[7] = radix(6, 1, 0, 3, 0)
    joint = focus.copy()
    joint[4] = make(4, 7, 1, 0, 0)
    joint[5] = pointer((1, 3, 2), 2, 0, 0, 2, 0)
    joint[6] = parallel((19, 15, 15, 15), 4, 2, 3, 6, 3)
    joint[7] = radix(5, 2, 2, 3, 1)
    area = [(HERE / f"area/case{i}.v").read_text() for i in range(1, 9)]
    area[2] = dict(sub_iter())["4_5_4_0"]
    area[4] = dict(acc_iter())["3_0_1_1_0"]
    area[5] = render(6, dense[5], "dense")
    abc = [(HERE / f"cases/case{i}.v").read_text() for i in range(1, 9)]
    abc[1] = sparse((10, 7, 7), 0, 1, 0)
    abc[2] = dict(sub_iter())["5_1_4_0"]
    abc[4] = compact(4, 1, 0, 3, 0)
    abc[5] = area[5]
    abc[6] = parallel((16, 16, 16, 16), 3, 2, 3, 4, 3)
    abc[7] = (HERE / "speed/case8.v").read_text()
    return {
        "dense": dense,
        "floor": floor,
        "focus": focus,
        "joint": joint,
        "abc_area": area,
        "abc_joint": abc,
    }


def render(i, rtl, name):
    if name == "abc_area" or i == 7 and name in ("dense", "floor"):
        return rtl
    if name == "abc_joint" and i in (1, 4, 6, 8):
        return rtl
    if i == 2:
        rtl = rtl.replace(
            "    wire advance =",
            "    // Compute the increment for odd inputs first. Only ties need the low bit.\n    wire advance =",
        )
    if i == 3:
        desc = "carry or borrow" if name == "dense" else "carry with a complemented subtrahend"
        rtl = rtl.replace(
            "    wire [M:0] k;", f"    // The chain represents {desc}.\n    wire [M:0] k;"
        )
    if i == 4:
        rtl = rtl.replace(
            "    wire [7:0] bn",
            """    // delta doubles as the select input for the next carry.
    // d follows a strict unsigned comparison independent of the subtract carry.
    wire [7:0] bn""",
        )
    if i == 5:
        rtl = rtl.replace(
            "    wire [9:0] prev",
            """    // Load masks the previous sum. On a stall the addend is zero.
    // Four unsigned bytes total at most 1020, so bit 9 cannot rise twice.
    wire [9:0] prev""",
        )
    if i == 6:
        rtl = rtl.replace(
            "    reg [1:0] ptr;",
            """    // ptr = 0 denotes empty even if FULL was high at the last reset.
    // The other three codes are permuted write addresses, with one reused at full.
    reg [1:0] ptr;""",
        )
    if i == 8:
        rtl = rtl.replace("        integer i;\n", "")
    if i in (2, 5, 7, 8):
        rtl = clean(i, rtl)
    return "\n".join(line.rstrip() for line in rtl.strip().splitlines()) + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--out", type=Path, default=ROOT / "regenerated")
    args = parser.parse_args()
    for name, designs in portfolios().items():
        for i, rtl in enumerate(designs, 1):
            v = render(i, rtl, name)
            rel = Path(name) / f"case{i}.v"
            if args.check:
                if (HERE / "sta" / rel).read_text() != v:
                    raise SystemExit(f"Changed: {rel}")
            else:
                (args.out / rel).parent.mkdir(parents=True, exist_ok=True)
                (args.out / rel).write_text(v)
    print("48 files checked" if args.check else f"Wrote sets under {args.out}")
