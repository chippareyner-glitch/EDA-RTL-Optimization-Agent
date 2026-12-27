"""Re-screen one representative per distinct area/delay pair on two versions and flows."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from explore import BASE, GOLD, HERE, WORK, run_map
import csv


def gain(row, base):
    return (1 - row[1] / base[1], 1 - row[2] / base[2])


def run(i, binary, jobs):
    script = [("yosys", True), (binary, False), (binary, True)]

    def stats(p, config):
        return run_map(i, p.read_text(), binary=config[0], alternate=config[1])

    baselines = [stats(GOLD / f"case{i}/rtl.v", cfg) for cfg in script]
    print(i, baselines, flush=True)

    def each(r):
        p = WORK / r["family"] / (r["variant"] + ".v")
        scores = [(1 - float(r["area_um2"]) / BASE[i][0], 1 - float(r["delay_ps"]) / BASE[i][1])]
        for cfg, base in zip(script, baselines):
            g = gain(stats(p, cfg), base)
            if min(g) <= 0:
                return
            scores.append(g)
        return (
            round(sum(0.5 * a + 0.3 * d for a, d in scores) / 4, 6),
            str(p.relative_to(WORK)),
            [(round(a * 100, 2), round(d * 100, 2)) for a, d in scores],
        )

    choices = {}
    with (HERE / "results/screen.csv").open() as stream:
        rows = list(csv.DictReader(stream))
    for r in rows:
        if int(r["case"]) == i and int(r["ppa_only_pass"]):
            choices.setdefault((r["area_um2"], r["delay_ps"]), r)
    choices = sorted(choices.values(), key=lambda r: float(r["screen_cost"]))
    with ThreadPoolExecutor(jobs) as pool:
        res = sorted(filter(None, pool.map(each, choices)), reverse=True)
    print(i, len(res), res[:4], flush=True)
    (WORK / f"multi{i}.json").write_text(json.dumps(res))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--mapper", required=True, help="Path to second Yosys executable")
    p.add_argument("--jobs", type=int, default=8)
    p.add_argument("ids", nargs="*", type=int, default=[5, 2, 3])
    args = p.parse_args()
    for i in args.ids:
        run(i, args.mapper, args.jobs)
