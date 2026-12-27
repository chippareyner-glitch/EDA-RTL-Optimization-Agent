"""Check whether native-STA candidates also help the project's ABC stime score."""

from shortlist import ROOT, frontier
from mapsta import HERE
import sys

sys.path.insert(0, str(HERE / "sweeps"))
from explore import BASE, run_map
from concurrent.futures import ThreadPoolExecutor, as_completed
from hashlib import sha256
import csv, json


def inputs(i):
    d = ROOT / f"match/c{i}"
    candidates = list(map(json.loads, (d / "rows.jsonl").read_text().splitlines()))
    selected = list(map(json.loads, (ROOT / f"pick/c{i}.jsonl").read_text().splitlines()))
    for k in [0, 0.2, 0.5, 1]:
        count = {3: 26, 5: 12, 6: 15}.get(i, 4)
        selected += sorted(candidates, key=lambda x: x["a"] + k * x["t"], reverse=True)[:count]
    for r in selected:
        if r["tag"].startswith("delta-"):
            continue
        yield r["tag"], d / (r["hash"][:16] + ".v")


def run(i):
    path = ROOT / f"abc{i}.jsonl"
    done = (
        {}
        if not path.exists()
        else {r["hash"]: r for r in map(json.loads, path.read_text().splitlines())}
    )
    a, t = BASE[i]

    def row(tag, h, area, delay):
        return dict(
            tag=tag, hash=h, metrics=[area, delay], a=100 * (1 - area / a), t=100 * (1 - delay / t)
        )

    def one(item):
        tag, p = item
        rtl = p.read_text()
        h = sha256(rtl.encode()).hexdigest()
        _, area, delay = run_map(i, rtl)
        return row(tag, h, area, delay)

    todo = {}
    for tag, p in inputs(i):
        h = sha256(p.read_bytes()).hexdigest()
        if h not in done:
            todo.setdefault(h, (tag, p))
    with path.open("a") as f, ThreadPoolExecutor(7) as pool:
        for result in as_completed([pool.submit(one, k) for k in todo.values()]):
            r = result.result()
            print(json.dumps(r), file=f, flush=True)
            done[r["hash"]] = r
    with (HERE / "results/screen.csv").open() as src:
        for r in csv.DictReader(src):
            if int(r["case"]) == i and int(r["ppa_only_pass"]):
                tag = r["family"] + "/" + r["variant"]
                done[tag] = row(tag, None, float(r["area_um2"]), float(r["delay_ps"]))
    valid = [r for r in done.values() if min(r["t"], r["a"]) > 0]
    print(
        i,
        len(todo),
        [(x["tag"], round(x["a"], 2), round(x["t"], 2)) for x in frontier(valid)][:7],
        flush=True,
    )


if __name__ == "__main__":
    for i in list(map(int, sys.argv[1:])) or range(1, 9):
        run(i)
