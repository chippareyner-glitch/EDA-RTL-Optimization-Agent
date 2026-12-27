"""Maximize the hardware part of the score over the measured eight-case pool."""

import argparse
import csv
import importlib
import json
from fractions import Fraction
from hashlib import sha256
from pathlib import Path
from statistics import mean

from run5 import OUT, STA, REFERENCE
import final4
import screen_data
from finalists import clean

RESULTS = STA.parent / "results"
ARCHIVE = RESULTS / "l5_screen.jsonl"
REPORT = RESULTS / "l5_sta.json"
PROFILE = "l5_best"
FAMILIES = (
    "bounds4",
    "cross1",
    "guard2",
    "inc7",
    "level6",
    "overlap2",
    "pairing1",
    "partial1",
    "skip2",
    "state5",
    "tail8",
    "window3",
    "write6",
)
CASES = range(1, 9)


def render(row):
    name = row["family"]
    if name not in FAMILIES:
        raise ValueError(name)
    module = importlib.import_module(name)
    s = module.build(*row["params"])
    if row["case"] != module.CASE or sha256(s.encode()).hexdigest() != row["hash"]:
        raise ValueError(f"Changed generator or parameters for {name}")
    return s


def check_archive(rows):
    found = {name: set() for name in FAMILIES}
    for r in rows:
        render(r)
        hashes = found[r["family"]]
        if r["hash"] in hashes:
            raise ValueError("Duplicate candidate within a family")
        hashes.add(r["hash"])
    for name in FAMILIES:
        expected = {
            sha256(s.encode()).hexdigest() for _, s in importlib.import_module(name).generate()
        }
        if expected != found[name]:
            raise ValueError(f"Incomplete or stale sweep for {name}")


def export():
    rows = []
    for name in FAMILIES:
        for row in final4.read(OUT / name / "rows.jsonl"):
            if row["family"] != name:
                raise ValueError(name)
            rows.append({k: row[k] for k in ("case", "family", "params", "hash", "metrics")})
    check_archive(rows)
    rows.sort(key=lambda r: (r["case"], r["family"], r["hash"]))
    ARCHIVE.write_text("".join(json.dumps(r, separators=(",", ":")) + "\n" for r in rows))


def baseline(i):
    return REFERENCE["rows"][i - 1]["original"]["flows"]


def gains(metrics, base):
    """Unrounded percent reductions. Each metric is pooled before taking ratios."""
    if len(metrics) != 2 or any(len(row) != 3 or min(row) <= 0 for row in metrics):
        raise ValueError("Expected two positive area/STA/pin triples")

    def reduction(col):
        before = sum(Fraction(str(flow[col])) for flow in base)
        after = sum(Fraction(str(flow[col])) for flow in metrics)
        return 100 * (1 - after / before)

    return reduction(0), reduction(1)


def score(metrics, base):
    area, timing = gains(metrics, base)
    return (5 * area + 3 * timing) / 10


def catalog():
    # Reuse confirmed files when measurements tie, then retain archive order.
    for path in (
        final4.REPORT,
        final4.final3.REPORT,
        RESULTS / "native_sta.json",
        RESULTS / "sta_comparison.json",
    ):
        data = json.loads(path.read_text())
        for key in ("mapper", "flow_order", "liberty_sha256", "specify_sha256", "metrics"):
            if data[key] != REFERENCE[key]:
                raise ValueError(f"Different measurement protocol in {path}")
        for row in data["rows"]:
            i = row["case"]
            if row["original"] != REFERENCE["rows"][i - 1]["original"]:
                raise ValueError("Baseline drift")
            for name in data["mean_gain_pct"]:
                yield dict(
                    case=i,
                    family="published",
                    params=[name],
                    hash=row[name]["sha256"],
                    metrics=row[name]["flows"],
                )
    for path in (final4.final3.ARCHIVE, final4.ARCHIVE, ARCHIVE):
        yield from final4.read(path)
    for i in CASES:
        for row in screen_data.load(i)[1]:
            yield dict(
                case=i, family="l2", params=[row["tag"]], hash=row["hash"], metrics=row["metrics"]
            )


def select(pool):
    # The eight summands are independent, so maximizing each one is exact.
    best = {}
    seen = {}
    for r in pool:
        i = r["case"]
        key = i, r["hash"]
        if key in seen:
            if seen[key] != r["metrics"]:
                raise ValueError(f"Conflicting measurements for {key}")
            continue
        seen[key] = r["metrics"]
        value = score(r["metrics"], baseline(i))
        if i not in best or value > best[i][0]:
            best[i] = (value, r)
    if set(best) != set(CASES):
        raise ValueError("Need all eight circuits")
    return [best[i][1] for i in CASES]


def optimistic_flows(row):
    return [
        [float(row[h + "_um2"]), int(row[h + "_pin_ps"]), int(row[h + "_pin_ps"])]
        for h in REFERENCE["flow_order"]
    ]


def check_bounds(best):
    # cell33 replaces each pin arc by its output maximum. Pin delay therefore
    # bounds the score from above when used ONLY in the candidate numerator.
    scores = {r["case"]: score(r["metrics"], baseline(r["case"])) for r in best}
    rechecked = {row["hash"]: row["metrics"] for row in final4.read(ARCHIVE)}
    pruned = 0
    with screen_data.ARCHIVE.open() as f:
        for row in csv.DictReader(f):
            if row["synth_cell_ps"]:
                continue
            i = int(row["case"])
            optimistic = optimistic_flows(row)
            measured = rechecked.get(row["sha256"])
            if measured is None:
                if score(optimistic, baseline(i)) > scores[i]:
                    raise ValueError(f"Remeasure {row['variant']} using both models")
                pruned += 1
            elif any(
                a != x or p != z or y < z
                for (a, _, p), (x, y, z) in zip(optimistic, measured, strict=True)
            ):
                raise ValueError("Inconsistent pin-delay bound")
    return pruned


def rtl(r):
    i = r["case"]
    if r["family"] == "published":
        name = r["params"][0]
        root = STA.parent if name in ("cases", "primary", "area") else STA
        s = (root / name / f"case{i}.v").read_text()
        if sha256(s.encode()).hexdigest() != r["hash"]:
            raise ValueError(f"Stale file from {name}")
        return s
    if r["family"] == "l2":
        raise ValueError(f"Rebuild and archive L2 winner {r['params']} before publishing")
    if r["family"] not in FAMILIES:
        return final4.rtl(i, r)
    s = render(r)
    if i in (2, 3, 4, 7, 8):
        s = clean(i, s)
    if i == 6:
        if s.count("can_write") == 1:
            s = "".join(line for line in s.splitlines(keepends=True) if "wire can_write =" not in line)
        s = s.replace("read_valid <= pop;\n\n", "read_valid <= pop;\n")
    if i == 5:
        s = s.replace(
            "    wire [7:0] raw_p",
            """    // A nonzero carry implies that both raw operands are enabled.
    wire [7:0] raw_p""",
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
    pool = list(catalog())
    best = select(pool)
    n = check_bounds(best)
    print(
        len(pool),
        "measurements,",
        len({r["hash"] for r in pool}),
        "distinct hashes,",
        n,
        "more bounded",
    )
    root = args.out or (STA if args.check else OUT / "rebuilt")
    dest = root / PROFILE
    if not args.check:
        dest.mkdir(exist_ok=True, parents=True)
    scores = []
    for i, r in enumerate(best, 1):
        scores.append(score(r["metrics"], baseline(i)))
        print(i, r["family"], r["params"], round(float(scores[-1]), 6), r["metrics"])
        path = dest / f"case{i}.v"
        if args.check:
            if path.read_text() != rtl(r):
                raise ValueError(f"Changed RTL in {path}")
        else:
            path.write_text(rtl(r))
    area, timing = [
        mean(column) for column in zip(*(gains(r["metrics"], baseline(r["case"])) for r in best))
    ]
    print(f"Mean reductions: area {float(area):.5f}%, delay {float(timing):.5f}%")
    print(f"Mean weighted gain: {float(mean(scores)):.6f} pp")


if __name__ == "__main__":
    main()
