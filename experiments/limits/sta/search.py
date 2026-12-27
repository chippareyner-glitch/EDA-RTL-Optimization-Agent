"""Generate area/timing tradeoffs for the public RTL. Recheck every finalist separately."""

from mapsta import BIN, LIB, ROOT, HERE, WORK, measure, timinglib, GOLD, FLOWS
from hashlib import sha256
from concurrent.futures import ThreadPoolExecutor, as_completed
from statistics import mean
import argparse, csv, sys, json, re, subprocess

sys.path.insert(0, str(HERE / "sweeps"))


def previous(i, limit):
    selected = {}
    for f in ("cases", "area", "speed", "portable"):
        yield f, (HERE / f / f"case{i}.v").read_text()
    if not limit:
        return
    with (HERE / "results/screen.csv").open() as src:
        for r in csv.DictReader(src):
            if int(r["case"]) != i:
                continue
            a, t = map(float, [r["area_um2"], r["delay_ps"]])
            selected.setdefault((a, t), r)
    front = []
    for p, r in sorted(selected.items()):
        if not front or p[1] < front[-1][0][1]:
            front.append((p, r))
    pool = (
        [r for p, r in front]
        + sorted(selected.values(), key=lambda r: float(r["area_um2"]))[:limit]
        + sorted(selected.values(), key=lambda r: float(r["screen_cost"]))[:limit]
    )
    for r in pool:
        f, k = r["family"], r["variant"]
        yield f + "-" + k, (WORK / f / (k + ".v")).read_text()


def scores(p, b):
    return [100 * (1 - mean(a[j] for a in p) / mean(a[j] for a in b)) for j in (0, 1)]


def run(i, items, flows, root, parallel=10):
    d = root / f"c{i}"
    d.mkdir(parents=True, exist_ok=True)
    timing = root / "timing.v"

    def evalone(path):
        return [measure(i, path, f, timing=timing) for f in flows]

    if not (d / "base.json").exists():
        (d / "base.json").write_text(json.dumps(evalone(GOLD / f"case{i}/rtl.v")))
    base = json.loads((d / "base.json").read_text())
    log = d / "rows.jsonl"
    done = {}
    if log.exists():
        done = {x["hash"]: x for x in map(json.loads, log.read_text().splitlines())}
    todo = {}
    for tag, v in items:
        h = sha256(v.encode()).hexdigest()
        if h not in done:
            todo.setdefault(h, (tag, v))
    print(i, base, len(todo), "to map", flush=True)

    def work(h):
        tag, v = todo[h]
        f = d / f"{h[:16]}.v"
        f.write_text(v)
        p = evalone(f)
        a, t = scores(p, base)
        return dict(hash=h, tag=tag, a=round(a, 5), t=round(t, 5), metrics=p)

    with ThreadPoolExecutor(parallel) as pool, log.open("a") as out:
        for f in as_completed([pool.submit(work, h) for h in todo]):
            r = f.result()
            done[r["hash"]] = r
            print(json.dumps(r), file=out, flush=True)
    valid = [r for r in done.values() if r["a"] > 0 and r["t"] > 0]
    front = []
    for r in sorted(valid, key=lambda r: (-r["a"], -r["t"])):
        if not front or r["t"] > front[-1]["t"]:
            front.append(r)
    print("front", i, [(x["tag"], round(x["a"], 2), round(x["t"], 2)) for x in front][:14], flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("ids", nargs="*", type=int, default=list(range(1, 9)))
    p.add_argument("--set", default="old")
    p.add_argument("--tag", default="match")
    p.add_argument("--limit", type=int, default=9)
    p.add_argument("--jobs", type=int, default=10)
    p.add_argument(
        "--flows", nargs="+", choices=["synth", "generic", "manual"], default=["synth", "generic"]
    )
    args = p.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9_-]+", args.tag):
        p.error("Use a simple directory name")
    if args.tag == "match" and args.flows != ["synth", "generic"]:
        p.error("Use a separate --tag for alternate flows")
    root = ROOT / args.tag
    root.mkdir(parents=True, exist_ok=True)
    timing = timinglib()
    config = {
        "mapper": subprocess.check_output([BIN, "-V"], text=True).strip(),
        "liberty": sha256(LIB.read_bytes()).hexdigest(),
        "timing": sha256(timing.encode()).hexdigest(),
        "recipes": [FLOWS[f] for f in args.flows],
        "inputs": [sha256((GOLD / f"case{i}/rtl.v").read_bytes()).hexdigest() for i in range(1, 9)],
    }
    manifest = root / "config.json"
    if manifest.exists() and json.loads(manifest.read_text()) != config:
        p.error("Cached runs have different inputs, tools or recipes. Select a fresh --tag.")
    manifest.write_text(json.dumps(config, indent=2) + "\n")
    (root / "timing.v").write_text(timing)
    for i in args.ids:
        if args.set == "old":
            items = previous(i, args.limit)
        else:
            import importlib

            items = importlib.import_module(args.set).generate(i)
        run(i, items, args.flows, root, args.jobs)
