"""Compare fixed L5 and L6 files under the same 28 two-flow combinations used in L4."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from itertools import combinations
import json
from statistics import mean
import subprocess
from unittest.mock import patch

from final6 import OUT, PROFILE, REPORT, RESULTS, STA, prev, score
from alignment4 import EXTRA
from bench import digest
from mapsta import BIN, FLOWS, GOLD, SHOT
from shortlist import design, write_models

SENSITIVITY = RESULTS / "l6_sensitivity.json"
PROFILES = (prev.PROFILE, PROFILE)


def pairs(data, profiles=PROFILES):
    for pair in combinations(data, 2):
        ref = [[data[f][i]["original"] for f in pair] for i in range(8)]
        errors = [
            [100 * abs(mean(v) / base - 1) for v, base in zip(zip(*row), SHOT[i + 1])]
            for i, row in enumerate(ref)
        ]
        summary = dict(pair=list(pair), baseline_mape_pct=[round(mean(e), 5) for e in zip(*errors)])
        for name in profiles:
            values = [score([data[f][i][name] for f in pair], base) for i, base in enumerate(ref)]
            summary[name] = round(float(mean(values)), 6)
        yield summary


def audit(jobs, profiles=PROFILES, paths=(prev.REPORT, REPORT), out=OUT):
    reports = {name: json.loads(path.read_text()) for name, path in zip(profiles, paths, strict=True)}
    current = reports[profiles[-1]]
    if subprocess.check_output([BIN, "-V"], text=True).strip() != current["mapper"]:
        raise ValueError("Mapper drift")
    work = out / "diagnostic"
    write_models(work)
    for name, h in current["specify_sha256"].items():
        if digest(work / f"{name}.v") != h:
            raise ValueError("Changed timing model")
    order = current["flow_order"]
    recipes = {f: FLOWS[f] for f in order}
    recipes.update(manual=FLOWS["manual"], **EXTRA)

    def run(task):
        f, i = task
        out = {}
        for name in ("original", *profiles):
            source = GOLD / f"case{i}/rtl.v" if name == "original" else STA / name / f"case{i}.v"
            r = reports.get(name, current)["rows"][i - 1][name]
            if digest(source) != r["sha256"]:
                raise ValueError(f"Changed design {source}")
            out[name] = design(i, source, f, work)
            if f in order and out[name] != r["flows"][order.index(f)]:
                raise ValueError(f"Changed mapping for {source}")
        return f, out

    data = {f: [] for f in recipes}
    with patch.dict(FLOWS, EXTRA), ThreadPoolExecutor(jobs) as pool:
        for f, res in pool.map(run, [(f, i) for f in recipes for i in range(1, 9)]):
            data[f].append(res)
    return dict(
        reports={p.name: digest(p) for p in paths},
        recipes=recipes,
        measurements=data,
        summary=list(pairs(data, profiles)),
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--jobs", type=int, default=7)
    p.add_argument("--save", action="store_true")
    args = p.parse_args()
    data = audit(args.jobs)
    target = SENSITIVITY if args.save else OUT / "sensitivity.json"
    target.write_text(json.dumps(data, indent=2) + "\n")
    for row in data["summary"]:
        print(row)
