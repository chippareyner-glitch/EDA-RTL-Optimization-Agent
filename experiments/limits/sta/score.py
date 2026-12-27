"""Validate and time the exact published RTL under two front ends and both arc models."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from statistics import mean
import subprocess
from shortlist import ROOT, TOP, BIN, GOLD, FLOWS, METHODS, write_models, design, gains
from mapsta import SHOT, LIB, HERE
from bench import verify, digest

LABELS = ["area_um2", "sta_ps", "pin_ps"]


def report(profiles, work, mapper, jobs, verify_all):
    write_models(work)

    def run(i):
        top = TOP[i]
        w = work / f"case{i}"
        original = GOLD / f"case{i}/rtl.v"

        def evaluate(path, tag):
            results = [design(i, path, f, work, mapper, w / tag / f) for f in FLOWS]
            return dict(sha256=digest(path), flows=results, avg=list(map(mean, zip(*results))))

        base = evaluate(original, "original")
        current = {"case": i, "top": top, "original": base, "screenshot": SHOT[i]}
        checked = {}
        for profile in profiles:
            directory = (
                HERE / profile
                if profile in ("cases", "area", "speed", "primary", "portable")
                else HERE / "sta" / profile
            )
            p = directory / f"case{i}.v"
            h = digest(p)
            if h not in checked:
                res = evaluate(p, profile)
                if verify_all:
                    res["proof"] = verify(i, original, p, w / profile / "verify")
                res["gain"] = gains(res["flows"], base["flows"])
                res["both_smaller"] = all(
                    all(a < b for a, b in zip(x, y)) for x, y in zip(res["flows"], base["flows"])
                )
                checked[h] = res
            current[profile] = checked[h]
            print(i, profile, current[profile]["gain"], current[profile]["both_smaller"], flush=True)
        return current

    with ThreadPoolExecutor(jobs) as pool:
        rows = list(pool.map(run, range(1, 9)))
    gain = {
        name: [round(mean(c), 5) for c in zip(*(r[name]["gain"] for r in rows))] for name in profiles
    }
    error = [
        round(100 * mean(abs(r["original"]["avg"][i] / r["screenshot"][i] - 1) for r in rows), 5)
        for i in range(2)
    ]
    return dict(
        mapper=subprocess.check_output([mapper, "-V"], text=True).strip(),
        verifier=subprocess.check_output(["yosys", "-V"], text=True).strip() if verify_all else None,
        liberty_sha256=digest(LIB),
        specify_sha256={k: digest(work / f"{k}.v") for k in METHODS},
        flow_order=FLOWS,
        metrics=LABELS,
        baseline_mape_pct=error,
        mean_gain_pct=gain,
        rows=rows,
    )


def main():
    p = argparse.ArgumentParser()
    p.add_argument("profiles", nargs="*", default=["dense", "floor", "focus", "joint"])
    p.add_argument("--mapper", default=BIN)
    p.add_argument("--jobs", type=int, default=5)
    p.add_argument("--tag", default="sta_final")
    p.add_argument("--save", type=Path)
    p.add_argument("--measure-only", action="store_true")
    p.add_argument("--strict", action="store_true")
    args = p.parse_args()
    if not all(s.replace("_", "").isalnum() for s in args.profiles + [args.tag]):
        p.error("Use simple folder names")
    if args.strict and args.measure_only:
        p.error("Strict requires verification")
    work = ROOT / args.tag
    result = report(args.profiles, work, args.mapper, args.jobs, not args.measure_only)
    path = args.save or work / "results.json"
    path.parent.mkdir(exist_ok=True, parents=True)
    path.write_text(json.dumps(result, indent=2) + "\n")
    print(result["mean_gain_pct"], result["baseline_mape_pct"])
    if args.strict and not all(
        row[name]["both_smaller"] for row in result["rows"] for name in args.profiles
    ):
        raise SystemExit("Area or timing regression in at least one flow or model")


if __name__ == "__main__":
    main()
