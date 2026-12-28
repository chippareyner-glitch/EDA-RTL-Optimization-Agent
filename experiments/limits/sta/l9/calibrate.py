"""Rescore the same shared-chain calibration set on ABC and both STA flows."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from itertools import product
import json
from pathlib import Path
from random import Random

from run9 import OUT
from bench import digest, verify, SynthEvaluator
from shortlist import TOP, GOLD, write_models, design, FLOWS
from weighted import score, baseline
from src.optimizer.carry_borrow import candidate, ports_for_arithmetic
from src.optimizer.rtlil_arith import _elaborate, _KEEP_UNDEFINED
from src.workflow.state import ppa_cost, improves

FIELDS = ("group", "first", "high", "polarity", "use_x")


def settings():
    grid = list(product([3, 4, 5, 6], [1, 2, 3, 4], [11, 13, 14, 15, 16], [0, 5, 10, 12, 15], [0, 1]))
    return [(4, 3, 14, 0, 0)] + Random(909).sample(grid, 104)


def calibrate(folder, jobs, options=None):
    folder = folder.resolve()
    write_models(folder)
    original, top = GOLD / "case3/rtl.v", TOP[3]
    source = original.read_text()
    spec = ports_for_arithmetic(source, top)
    (folder / "input.v").write_text(source)
    mod = _elaborate(source, top, _KEEP_UNDEFINED, folder, None)["modules"][top]
    baseline_abc = asdict(SynthEvaluator().evaluate(original, top, folder / "original"))
    ref = [design(3, original, f, folder) for f in FLOWS]
    if ref != baseline(3):
        raise ValueError("STA baseline drift")

    def measure(k):
        options = dict(zip(FIELDS, k))
        w = folder / "_".join(map(str, k))
        w.mkdir(exist_ok=True)
        path = w / "candidate.v"
        path.write_text(candidate(mod, spec, source, top, **options))
        abc = asdict(SynthEvaluator().evaluate(path, top, w / "abc"))
        flows = [design(3, path, f, folder) for f in FLOWS]
        ag = 100 * (ppa_cost(baseline_abc, baseline_abc) - ppa_cost(abc, baseline_abc))
        return dict(
            params=k,
            sha256=digest(path),
            abc=abc,
            abc_pp=round(ag, 6),
            abc_ok=improves(abc, baseline_abc, baseline_abc),
            flows=flows,
            sta_pp=round(float(score(flows, ref)), 6),
        )

    with ThreadPoolExecutor(jobs) as pool:
        rows = list(pool.map(measure, settings() if options is None else options))
    by_abc = sorted(rows, key=lambda r: -r["abc_pp"])
    by_sta = sorted(rows, key=lambda r: -score(r["flows"], ref))
    abc_best = next(r for r in by_abc if r["abc_ok"])
    sta_best = by_sta[0]
    ranks = dict(
        abc_choice_on_sta=by_sta.index(abc_best) + 1, sta_choice_on_abc=by_abc.index(sta_best) + 1
    )
    lesson = dict(
        ranks=ranks,
        admitted=sum(r["abc_ok"] for r in rows),
        abc_choice=abc_best["params"],
        sta_choice=sta_best["params"],
    )
    print(lesson, abc_best, sta_best, flush=True)
    (folder / "lesson.json").write_text(json.dumps(lesson, indent=2) + "\n")
    for r in (abc_best, sta_best):
        w = folder / "_".join(map(str, r["params"]))
        r["proof"] = verify(3, original, w / "candidate.v", w / "verify")
    return dict(fields=FIELDS, baseline_abc=baseline_abc, baseline_sta=ref, lesson=lesson, rows=rows)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--work", type=Path, default=OUT / "calibrate")
    p.add_argument("--jobs", type=int, default=6)
    p.add_argument("--save", type=Path)
    args = p.parse_args()
    result = calibrate(args.work, args.jobs)
    (args.save or args.work / "results.json").write_text(json.dumps(result, indent=2) + "\n")
