"""Audit how much the choice of two front ends changes the baseline and one fixed RTL."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from itertools import combinations
import json
from statistics import mean
from unittest.mock import patch
from run4 import STA, OUT
from shortlist import design, write_models, gains
from mapsta import FLOWS, SHOT, GOLD
from bench import digest

REPORT = STA.parent / "results/l4_sta.json"
EXTRA = {
    "alu_off": FLOWS["synth"] + " -noalumacc",
    "alu_off_generic": FLOWS["generic"] + " -noalumacc",
    "share_off": FLOWS["synth"] + " -noshare -nofsm",
    "share_off_generic": FLOWS["generic"] + " -noshare -nofsm",
    "manual_alu": "proc; flatten; opt; memory_map; opt; alumacc; opt; techmap; opt",
}


def pairs(data):
    for names in combinations(data, 2):
        records = []
        for i in range(8):
            ref = [data[f][i]["original"] for f in names]
            c = [data[f][i]["l4_area"] for f in names]
            baseline = list(map(mean, zip(*ref)))
            err = [abs(y - x) / x * 100 for x, y in zip(SHOT[i + 1], baseline)]
            passed = all(x < y for v, w in zip(c, ref) for x, y in zip(v, w))
            records.append((err, gains(c, ref), passed))
        yield dict(
            pair=names,
            baseline_mape_pct=[round(mean(t), 5) for t in zip(*(r[0] for r in records))],
            gain_pct=[round(mean(t), 5) for t in zip(*(r[1] for r in records))],
            strict_cases=sum(r[2] for r in records),
        )


def audit(jobs):
    reported = json.loads(REPORT.read_text())
    work = OUT / "diagnostic"
    write_models(work)
    for name, sha in reported["specify_sha256"].items():
        if digest(work / f"{name}.v") != sha:
            raise ValueError("Changed arc model")
    recipes = {name: FLOWS[name] for name in reported["flow_order"]}
    recipes.update(manual=FLOWS["manual"], **EXTRA)

    def run(task):
        f, i = task
        row = reported["rows"][i - 1]
        result = {}
        for label, source in [
            ("original", GOLD / f"case{i}/rtl.v"),
            ("l4_area", STA / "l4_area" / f"case{i}.v"),
        ]:
            if digest(source) != row[label]["sha256"]:
                raise ValueError("Changed design")
            result[label] = design(i, source, f, work)
            if f in reported["flow_order"]:
                if result[label] != row[label]["flows"][reported["flow_order"].index(f)]:
                    raise ValueError("Frozen measurements changed")
        return f, result

    data = {name: [] for name in recipes}
    tasks = [(f, i) for f in recipes for i in range(1, 9)]
    with patch.dict(FLOWS, EXTRA), ThreadPoolExecutor(jobs) as pool:
        for f, result in pool.map(run, tasks):
            data[f].append(result)
    return dict(
        source_report_sha256=digest(REPORT),
        recipes=recipes,
        measurements=data,
        summary=list(pairs(data)),
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--jobs", type=int, default=5)
    p.add_argument("--save", type=str, default=OUT / "diagnostic.json")
    args = p.parse_args()
    result = audit(args.jobs)
    with open(args.save, "w") as out:
        print(json.dumps(result, indent=2), file=out)
    for row in result["summary"]:
        print(row)
