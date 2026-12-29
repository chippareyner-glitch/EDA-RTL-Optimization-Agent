"""Summarize one experiment when its measurements finish, keeping failures too."""

import json
import importlib
import run14
from weighted import baseline, score, gains
from final13 import REPORT, PROFILE


def summarize(rows):
    name = rows[0]["family"]
    gen = importlib.import_module(name)
    i = gen.CASE
    if any(r["case"] != i or r["family"] != name for r in rows):
        raise ValueError("mixed experiments")
    ref = baseline(i)
    parent = json.loads(REPORT.read_text())["rows"][i - 1][PROFILE]["flows"]
    old = score(parent, ref)
    ranked = sorted(
        ((score(r["metrics"], ref), r["hash"], r) for r in rows), key=lambda t: (-t[0], t[1])
    )
    best, sha, winner = ranked[0]
    g = gains(winner["metrics"], ref)

    def shift(j):
        return round((sum(m[j] for m in winner["metrics"]) - sum(m[j] for m in parent)) / 2, 6)

    return dict(
        family=name,
        case=i,
        hypothesis=gen.HYPOTHESIS,
        guard=gen.GUARD,
        trials=len(rows),
        above_l13=sum(x > old for x, _, _ in ranked),
        prior_pp=round(float(old), 6),
        best_pp=round(float(best), 6),
        delta_pp=round(float(best - old), 6),
        area_change=shift(0),
        delay_change=shift(1),
        reductions=[round(float(x), 6) for x in g],
        candidate=sha,
        params=winner["params"],
        decision="retain_for_proof" if best > old else "keep_l13",
        guidance=gen.WIN if best > old else gen.MISS,
    )


def record(folder, name):
    d = folder / name
    data = summarize(list(map(json.loads, (d / "rows.jsonl").read_text().splitlines())))
    (d / "lesson.json").write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(data, ensure_ascii=False), flush=True)


def journal(rows):
    """Use the experimental plan as the stable order, independent of completion races."""
    entries = []
    incumbent = {}
    parents = json.loads(REPORT.read_text())["rows"]
    for name in run14.FAMILIES:
        group = [r for r in rows if r["family"] == name]
        data = summarize(group)
        case = data["case"]
        ref = baseline(case)
        best = max(score(r["metrics"], ref) for r in group)
        prior = score(parents[case - 1][PROFILE]["flows"], ref)
        previous, level = incumbent.get(case, (PROFILE, prior))
        entry = dict(**data, previous_best=previous, incremental_pp=round(float(best - level), 6))
        entry["observed"] = importlib.import_module(name).OBSERVED
        entry["net_gain_pp"] = max(entry["incremental_pp"], 0.0)
        entry["action"] = "advance_to_proof" if best > level else "keep_previous"
        if best > level:
            incumbent[case] = (name, best)
        entry["retained"] = incumbent.get(case, (PROFILE,))[0]
        entries.append(entry)
    return entries


def archive_journal(records, dest, check):
    entries = journal(list(records))
    if check:
        if entries != json.loads(dest.read_text()):
            raise ValueError("Unexpected lesson or score drift")
    else:
        for item in entries:
            initial = json.loads((run14.OUT / item["family"] / "lesson.json").read_text())
            if initial != {
                k: v
                for k, v in item.items()
                if k
                not in (
                    "observed",
                    "previous_best",
                    "incremental_pp",
                    "retained",
                    "net_gain_pp",
                    "action",
                )
            }:
                raise ValueError(f"Lesson drift for {item['family']}")
        dest.write_text(json.dumps(entries, ensure_ascii=False, indent=2) + "\n")
