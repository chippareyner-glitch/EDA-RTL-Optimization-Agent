"""Offline budget ablation on archived synthesis trials, without testbench outcomes.

A policy sees only the score returned by an attempted candidate. Families share
the same random candidate order across policies. The score is always relative
to the original design, and deltas are measured against the previous delivery.
"""

import argparse
from collections import defaultdict
import json
from pathlib import Path
from random import Random
from statistics import mean
from run8 import STA
from weighted import baseline, score

RESULTS = STA.parent / "results"
SEEDS = 128


def load(round_number):
    previous = f"l{round_number - 1}"
    rows = json.loads((RESULTS / f"{previous}_sta.json").read_text())["rows"]
    refs = {r["case"]: baseline(r["case"]) for r in rows}
    best = {r["case"]: score(r[previous + "_best"]["flows"], refs[r["case"]]) for r in rows}
    families = defaultdict(list)
    seen = set()
    with (RESULTS / f"l{round_number}_screen.jsonl").open() as f:
        for line in f:
            rec = json.loads(line)
            i = rec["case"]
            if (i, rec["hash"]) in seen:
                continue
            seen.add((i, rec["hash"]))
            delta = score(rec["metrics"], refs[i]) - best[i]
            families[i, rec["family"]].append(float(delta))
    return dict(sorted(families.items()))


def replay(families, budget, rng):
    # Two policies see the same first two samples per family. The adaptive
    # policy then takes three trials from families closest to the current
    # best for their design and one from the round-robin queue. Ties use
    # the shuffled key order. Zero gain means retaining the previous RTL.
    keys = list(families)
    rng.shuffle(keys)
    samples = {key: rng.sample(families[key], min(len(families[key]), budget)) for key in keys}

    def run(adaptive):
        values = defaultdict(float)
        trials = defaultdict(int)
        peaks = defaultdict(lambda: float("-inf"))
        rr = 0
        for step in range(budget):
            avail = [key for key in keys if trials[key] < len(samples[key])]
            if not avail:
                break
            if adaptive and step >= 2 * len(keys) and (step - 2 * len(keys)) % 4 != 3:
                key = max(avail, key=lambda key: peaks[key] - values[key[0]])
            else:
                while keys[rr % len(keys)] not in avail:
                    rr += 1
                key = keys[rr % len(keys)]
                rr += 1
            result = samples[key][trials[key]]
            trials[key] += 1
            peaks[key] = max(peaks[key], result)
            values[key[0]] = max(values[key[0]], result)
        return sum(values.values()) / 8

    return run(False), run(True)


def summarize(n):
    families = load(n)
    stats = {}
    best = defaultdict(float)
    for (i, name), values in families.items():
        stats[name] = dict(
            case=i,
            distinct=len(values),
            above_previous=sum(v > 0 for v in values),
            best_delta_pp=round(max(values), 6),
        )
        best[i] = max(best[i], max(values))

    def stats_for_budget(b, pairs):
        return dict(
            budget=b,
            round_robin_pp=round(mean(x for x, y in pairs), 6),
            adaptive_pp=round(mean(y for x, y in pairs), 6),
            adaptive_better=sum(y > x + 1e-10 for x, y in pairs),
            adaptive_worse=sum(y < x - 1e-10 for x, y in pairs),
        )

    def compare(b, pools):
        pairs = []
        for seed in range(SEEDS):
            rng = Random(seed)
            rows = [replay(pool, b, rng) for pool in pools]
            pairs.append(tuple(map(sum, zip(*rows))))
        return stats_for_budget(b, pairs)

    by_case = [{k: v for k, v in families.items() if k[0] == i} for i in sorted(best)]
    return dict(
        families=stats,
        all_pp=round(sum(best.values()) / 8, 6),
        sample_seeds=SEEDS,
        ablation=[compare(b, [families]) for b in (64, 128, 256)],
        per_active_design=[compare(b, by_case) for b in (8, 16, 32)],
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--save")
    args = p.parse_args()
    s = json.dumps({f"l{n}": summarize(n) for n in [7, 8]}, indent=2) + "\n"
    if args.save:
        Path(args.save).write_text(s)
    else:
        print(s, end="")
