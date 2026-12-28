"""Rebuild L6 winners and compare measured RTL with the entire archived pool."""

import argparse
from hashlib import sha256
import importlib
import json
from pathlib import Path
from statistics import mean

from run6 import STA, OUT, FAMILIES, parent
import weighted as prev
from weighted import baseline, gains, score, select, check_bounds, RESULTS, REFERENCE

ARCHIVE = RESULTS / "l6_screen.jsonl"
REPORT = RESULTS / "l6_sta.json"
PROFILE = "l6_best"


def digest(s):
    return sha256(s.encode()).hexdigest()


def render(r):
    name = r["family"]
    if name not in FAMILIES:
        raise ValueError(name)
    gen = importlib.import_module(name)
    s = gen.build(*r["params"])
    if gen.CASE != r["case"] or digest(s) != r["hash"]:
        raise ValueError(f"Unexpected source or case for {name}")
    return s


def audit(rows):
    hashes = {name: set() for name in FAMILIES}
    for r in rows:
        render(r)
        records = hashes[r["family"]]
        if r["hash"] in records:
            raise ValueError(f"Duplicate candidate in {r['family']}")
        records.add(r["hash"])
    for name, records in hashes.items():
        gen = importlib.import_module(name)
        if Path(gen.__file__).parent != STA / "l6":
            raise ValueError(f"Conflicting module name {name}")
        expected = {digest(s) for _, s in gen.generate()}
        if records != expected:
            raise ValueError(
                f"{name} has {len(expected-records)} missing and {len(records-expected)} stale records"
            )


def export():
    rows = []
    for name in FAMILIES:
        for r in prev.final4.read(OUT / name / "rows.jsonl"):
            if r["family"] != name:
                raise ValueError(name)
            rows.append({k: r[k] for k in ("case", "family", "params", "hash", "metrics")})
    audit(rows)
    rows.sort(key=lambda r: (r["case"], FAMILIES.index(r["family"]), r["hash"]))
    ARCHIVE.write_text("".join(json.dumps(r, separators=(",", ":")) + "\n" for r in rows))


def catalog():
    # Reuse independently verified L5 files for any tie, including the fallback parameters.
    old = json.loads(prev.REPORT.read_text())
    for key in ("mapper", "flow_order", "liberty_sha256", "specify_sha256", "metrics"):
        if old[key] != REFERENCE[key]:
            raise ValueError(f"Protocol mismatch on {key}")
    for r in old["rows"]:
        i = r["case"]
        if r["original"] != REFERENCE["rows"][i - 1]["original"]:
            raise ValueError(f"Baseline drift for case {i}")
        design = r[prev.PROFILE]
        yield dict(
            case=i, family=prev.PROFILE, params=[], hash=design["sha256"], metrics=design["flows"]
        )
    yield from prev.catalog()
    yield from prev.final4.read(ARCHIVE)


def rtl(r):
    i = r["case"]
    if r["family"] == prev.PROFILE:
        s = parent(i)
        if digest(s) != r["hash"]:
            raise ValueError(f"Changed L5 file for case {i}")
        return s
    if r["family"] not in FAMILIES:
        return prev.rtl(r)
    s = render(r)
    if i in (2, 3, 4, 7):
        s = prev.clean(i, s)
    if i == 1:
        lines = s.splitlines(keepends=True)
        s = "".join(
            line
            for line in lines
            if not any(f"wire n{j} =" in line and s.count(f"n{j}") == 1 for j in (1, 3))
        )
        s = s.replace(
            "    wire s =",
            """    // The lower and upper output banks share the upper input selections.
    wire s =""",
        )
    if i == 5:
        s = s.replace("    assign c[1] = (g[0] | (p[0] & (c[0])));", "    assign c[1] = g[0];")
        s = s.replace(
            "    (* keep *) wire gen5 =",
            """    // Bits 2..4 and 6..7 each form a group generate and propagate pair.
    (* keep *) wire gen5 =""",
        )
        s = s.replace("} ^ 3'd0;", "};")
    if i == 6:
        if s.count("select_slot") == 1:
            a = s.index("    wire [3:0] select_slot")
            s = s[:a] + s[s.index(";\n", a) + 2 :]
        s = s.replace("state ^ 3'd0;", "state;")
        s = s.replace(
            "    reg [2:0] state;",
            """    // levels[i] marks a depth of at least i+1. FULL may be stale at depth zero.
    // The redundant EMPTY term in next_full preserves X before the first reset.
    reg [2:0] state;""",
        )
    if i == 7:
        s = s.replace(
            "        reg [2:0] valid;",
            """        // Five independent local sums, then carry adjustment and output capture.
        // The external latency and enable sequence are unchanged.
        reg [2:0] valid;""",
        )
    return "\n".join(line.rstrip() for line in s.strip().splitlines()) + "\n"


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--export", action="store_true")
    p.add_argument("--check", action="store_true")
    p.add_argument("--out", type=Path)
    args = p.parse_args()
    if args.export:
        export()
    elif args.check:
        audit(prev.final4.read(ARCHIVE))
    pool = list(catalog())
    best = select(pool)
    print(
        len(pool),
        "measurements,",
        len({r["hash"] for r in pool}),
        "distinct hashes,",
        check_bounds(best),
        "more bounded",
    )
    dest = (args.out or (STA if args.check else OUT / "rebuilt")) / PROFILE
    if not args.check:
        dest.mkdir(exist_ok=True, parents=True)
    scores = []
    for i, r in enumerate(best, 1):
        value = score(r["metrics"], baseline(i))
        scores.append(value)
        print(i, r["family"], r["params"], round(float(value), 6), r["metrics"])
        path = dest / f"case{i}.v"
        if args.check:
            if path.read_text() != rtl(r):
                raise ValueError(f"Changed RTL in {path}")
        else:
            path.write_text(rtl(r))
    area, timing = map(mean, zip(*(gains(r["metrics"], baseline(r["case"])) for r in best)))
    print(f"Mean reductions: area {float(area):.5f}%, delay {float(timing):.5f}%")
    print(f"Mean weighted gain: {float(mean(scores)):.6f} pp")


if __name__ == "__main__":
    main()
