"""Recreate the selected portfolios from the generator parameters."""

from pathlib import Path
from hashlib import sha256
import json
import argparse
import re
from explore import HERE, WORK, sub, accu
from small import barrel
from shift import shift
from modes import mode
from rounding import block
from round_prefix import prefix
from sub3 import new
from div16 import div
from compact_acc import build
from accel import make as carry_skip
from compact_stack import make as stack
from pipeline import pipe
from packed import packed
from radix_fast import make as radix


def finalists():
    preferred = [
        shift((2, 3, 0, 1), 1, 1, 2, 0),
        mode((9, 15), 0, 3, 0),
        sub(4, 2, 8, 0, 1, 0),
        div(5, 0, 6, 0, 257),
        build(5, 1, 2, 3, 0),
        stack(0, 0, 1, 1, 1),
        packed(1, 1, 4, 0, 0),
        radix(1, 3, 0, 0, 0, 1),
    ]
    area = [
        barrel((0, 1, 2), 0, 0, 0, 0, 1),
        prefix((11, 6, 7), 0, 2, 1, 0),
        preferred[2],
        div(5, 0, 4, 0, 257),
        accu(1, 3, 3, 1),
        preferred[5],
        pipe((28, 18, 18), 5, 2, 0, 0, 0),
        radix(1, 2, 1, 1, 3, 0),
    ]
    speed = [
        shift((0, 1, 2, 3), 1, 0, 2, 1),
        block((11, 7, 6), 0, 3, 0),
        new(4, 9, 9, 0, 0),
        div(5, 0, 6, 0, 511),
        preferred[4],
        stack(0, 2, 0, 1, 1),
        preferred[6],
        preferred[7],
    ]
    primary = preferred.copy()
    primary[1], primary[5] = speed[1], speed[5]
    portable = preferred.copy()
    portable[1] = prefix((9, 8, 7), 2, 2, 3, 0)
    portable[2] = new(4, 5, 0, 0, 1)
    portable[4] = carry_skip(3, 0, 0, 1, 1)
    return {"cases": preferred, "area": area, "speed": speed, "primary": primary, "portable": portable}


def clean(i, rtl):
    if i == 2:
        rtl = re.sub(r"^    wire (?:even_mode|rdn|rup|direct) = .*?;\n", "", rtl, flags=re.M)
        rtl = rtl.replace(
            "// Illegal rounding modes poison every result bit.",
            "// Match the all-X arithmetic result for modes 5 through 7.",
        )
    if i == 3:
        rtl = rtl.replace("    wire [M-1:0] u = A ^ {M{same}};\n", "")
        rtl = rtl.replace(
            "    wire [M-1:0] p =",
            """    // Addition propagates when A and B differ, subtraction when equal.
    // Otherwise B is both the carry-out and the borrow-out.
    wire [M-1:0] p =""",
        )
    if i == 4:
        rtl = rtl.replace(
            "    wire [7:0] bn",
            """    // Compare strictly with B using cin=0. Subtraction uses cin=1.
    // Keep just eight bits of each remainder, even on overflow.
    wire [7:0] bn""",
        )
    if i == 5:
        rtl = rtl.replace(
            "    wire go =",
            """    // Gray sequence 00, 01, 11, 10. A stall can occur only at 00.
    wire go =""",
        )
    if i == 7:
        a, b = rtl.split("    end else begin : original_widths\n")
        b, c = b.rsplit("    end\nendgenerate", 1)
        b = "\n".join("        " + line if line.strip() else "" for line in b.splitlines())
        rtl = (
            a
            + "    end else begin : original_widths\n        // Keep the literal slice bounds of the reference for other widths.\n"
            + b
            + "\n    end\nendgenerate"
            + c
        )
        rtl = re.sub(
            r"(begin : increment\n)(.*?)(\n                end)",
            lambda m: m[1] + "\n".join("    " + line for line in m[2].splitlines()) + m[3],
            rtl,
            flags=re.S,
        )
    if i == 8:
        rtl = rtl.replace(
            "    reg [7:0] NEG_DIVISOR;",
            """    // A nonzero negated divisor always has its original ninth bit set.
    // Zero produces no carry even after dropping that bit.
    reg [7:0] NEG_DIVISOR;""",
        )
    return (
        re.sub(r"\n{3,}", "\n\n", "\n".join(line.rstrip() for line in rtl.splitlines())).strip() + "\n"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=WORK / "regenerated")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    sets = finalists()
    for profile, variants in sets.items():
        if args.check:
            report = "balanced" if profile == "cases" else profile
            rows = json.loads((HERE / f"results/{report}.json").read_text())["rows"]
        for i, rtl in enumerate(variants, 1):
            path = Path(profile) / f"case{i}.v"
            text = clean(i, rtl)
            if args.check:
                if (HERE / path).read_text() != text:
                    raise SystemExit(f"Different RTL: {path}")
                if sha256(text.encode()).hexdigest() != rows[i - 1]["candidate"]["sha256"]:
                    raise SystemExit(f"Stale measurement: {path}")
            else:
                (args.out / path).parent.mkdir(parents=True, exist_ok=True)
                (args.out / path).write_text(text)
    print(f"{len(sets)} portfolios checked" if args.check else f"Wrote portfolios under {args.out}")
