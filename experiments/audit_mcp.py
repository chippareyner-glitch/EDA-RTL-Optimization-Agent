"""Validate the emitted RTL and report consistency, then make a portable comparison."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
from statistics import mean

from src.config import WORKSPACE_ROOT
from src.workflow.state import ppa_cost, sta_verdict


def audit(folder):
    report = json.loads((folder / "result.json").read_text())
    case, selected = report["case"], report["selected"]
    base = report["design"]["gold"]
    final = report["final"]
    history = report["history"]
    assert not report["errors"] and len(history) == 4 and not report.get("usage_unknown")
    assert base["delay_ps"] > 0 and final["delay_ps"] > 0
    if selected == "gold":
        original = WORKSPACE_ROOT / f"opti_demo_repo/opti_demo-main/case/case{case}/rtl.v"
        assert final == base
    else:
        original = folder / "run" / selected / "candidate.v"
        winner = next(x for x in history if x.get("id") == selected)
        assert winner["metrics"] == final and sta_verdict(base, final)["accepted"]
        assert any(c["candidate"] == selected and c["formal"] and c["sim"] and c["accepted"]
                   for c in report["checks"])
    rtl = (folder / "optimized.v").read_bytes()
    assert rtl == original.read_bytes()
    return dict(policy=report["policy"], case=case, selected=selected, area=final["area"],
                delay_ps=final["delay_ps"], base_area=base["area"], base_delay=base["delay_ps"],
                cost=ppa_cost(final, base), tokens=report["tokens"], calls=report["attempts"],
                seconds=report["runtime_s"], failed=sum("metrics" not in r for r in history),
                trace=" ".join(f"{x['parent']}/{x['recipe']}->{x.get('id','failed')}" for x in history),
                sha256=hashlib.sha256(rtl).hexdigest())


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("folders", nargs="+", type=Path, help="Policy directories with case1..case8")
    parser.add_argument("--csv", type=Path, required=True)
    args = parser.parse_args()
    all_rows = []
    baselines = None
    for folder in args.folders:
        rows = [audit(folder / f"case{i}") for i in range(1, 9)]
        assert all(row["case"] == i and row["policy"] == folder.name for i, row in enumerate(rows, 1))
        pairs = [(r["base_area"], r["base_delay"]) for r in rows]
        if baselines is None:
            baselines = pairs
        assert baselines == pairs
        def total(key):
            return sum(r[key] for r in rows)
        print(folder.name, sum(r["selected"] != "gold" for r in rows), "wins",
              total("failed"), "failed actions", total("calls"), "API attempts", total("tokens"), "tokens",
              round(total("seconds"), 2), "s", round(total("area"), 3), round(total("delay_ps"), 2),
              "area/delay total changes (%)", round(100*(total("area")/total("base_area")-1), 2),
              round(100*(total("delay_ps")/total("base_delay")-1), 2),
              "mean cost", round(mean(r["cost"] for r in rows), 5))
        all_rows.extend(rows)
    with args.csv.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=all_rows[0].keys(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(all_rows)


if __name__ == "__main__":
    main()
