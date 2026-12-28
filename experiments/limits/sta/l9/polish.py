"""Measure interaction between carry grouping and the agent's existing gate rewrite."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
import json
from pathlib import Path

from run9 import OUT
from bench import digest, verify, SynthEvaluator
from shortlist import TOP, GOLD, write_models, design, FLOWS
from weighted import score, baseline, RESULTS
from src.optimizer.rtlil_arith import generate_rtlil_candidate
from src.workflow.state import ppa_cost, improves

MODE = "xsafe-simple-gates"


def experiment(folder, jobs, grid):
    original, top = GOLD / "case3/rtl.v", TOP[3]
    work = folder / "polish"
    write_models(work)
    ref = baseline(3)
    abc_base = grid["baseline_abc"]

    def measure(r):
        k = r["params"]
        name = "_".join(map(str, k))
        path = folder / name / "candidate.v"
        if digest(path) != r["sha256"]:
            raise ValueError(f"Different seed for {k}")
        d = work / name
        text = generate_rtlil_candidate(path.read_text(), original.read_text(), top, MODE, d / "gen")
        new = d / "polished.v"
        new.write_text(text)
        abc = asdict(SynthEvaluator().evaluate(new, top, d / "abc"))
        flows = [design(3, new, f, work) for f in FLOWS]
        ag = 100 * (ppa_cost(abc_base, abc_base) - ppa_cost(abc, abc_base))
        return dict(
            params=k,
            sha256=digest(new),
            abc=abc,
            abc_pp=round(ag, 6),
            abc_ok=improves(abc, abc_base, abc_base),
            flows=flows,
            sta_pp=round(float(score(flows, ref)), 6),
        )

    with ThreadPoolExecutor(jobs) as pool:
        rows = list(pool.map(measure, grid["rows"]))
    a = max((r for r in rows if r["abc_ok"]), key=lambda r: r["abc_pp"])
    b = max(rows, key=lambda r: score(r["flows"], ref))
    lesson = dict(
        abc_choice=a["params"],
        sta_choice=b["params"],
        admitted=sum(r["abc_ok"] for r in rows),
        abc_increases=sum(r["abc_pp"] > s["abc_pp"] for r, s in zip(rows, grid["rows"])),
        sta_increases=sum(r["sta_pp"] > s["sta_pp"] for r, s in zip(rows, grid["rows"])),
    )
    print(lesson, a, b, flush=True)
    (work / "lesson.json").write_text(json.dumps(lesson, indent=2) + "\n")
    for row in (a, b):
        w = work / "_".join(map(str, row["params"]))
        row["proof"] = verify(3, original, w / "polished.v", w / "verify")
    return dict(mode=MODE, lesson=lesson, rows=rows)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--work", type=Path, default=OUT / "calibrate")
    p.add_argument("--jobs", type=int, default=8)
    p.add_argument("--grid", type=Path, default=RESULTS / "l9_calibration.json")
    p.add_argument("--save", type=Path)
    args = p.parse_args()
    result = experiment(args.work.resolve(), args.jobs, json.loads(args.grid.read_text()))
    (args.save or args.work / "polish.json").write_text(json.dumps(result, indent=2) + "\n")
