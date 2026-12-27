"""Measure new candidates with the frozen L2 mapper and both timing models."""

import sys, json, argparse, importlib, subprocess
from pathlib import Path
from hashlib import sha256
from concurrent.futures import ThreadPoolExecutor, as_completed

STA = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(STA), str(STA.parent / "sweeps")]
from shortlist import ROOT, GOLD, BIN, FLOWS, write_models, design, gains, frontier

OUT = ROOT / "l3"
REFERENCE = json.loads((STA.parent / "results/native_sta.json").read_text())


def screen(module, n):
    gen = importlib.import_module(module)
    i = gen.CASE
    d = OUT / module
    write_models(d)
    if subprocess.check_output([BIN, "-V"], text=True).strip() != REFERENCE["mapper"]:
        raise ValueError("Set STA_YOSYS to the L2 mapper")
    base = [design(i, GOLD / f"case{i}/rtl.v", f, d) for f in FLOWS]
    if base != REFERENCE["rows"][i - 1]["original"]["flows"]:
        raise ValueError("Baseline drift")
    cache = d / "rows.jsonl"
    done = (
        {r["hash"]: r for r in map(json.loads, cache.read_text().splitlines())}
        if cache.exists()
        else {}
    )
    cases = {}
    for k, v in gen.generate():
        h = sha256(v.encode()).hexdigest()
        if h not in done:
            cases.setdefault(h, (k, v))
    print(module, len(cases), "new", len(done), "cached", flush=True)

    def one(h):
        k, v = cases[h]
        p = d / (h[:16] + ".v")
        p.write_text(v)
        m = [design(i, p, f, d) for f in FLOWS]
        a, t, pin = gains(m, base)
        strict = all(all(x < y for x, y in zip(z, b)) for z, b in zip(m, base))
        return dict(
            case=i, family=module, params=k, hash=h, metrics=m, a=a, t=t, pin=pin, strict=strict
        )

    with ThreadPoolExecutor(n) as pool, cache.open("a") as file:
        for fut in as_completed([pool.submit(one, h) for h in cases]):
            r = fut.result()
            print(json.dumps(r), file=file, flush=True)
            done[r["hash"]] = r
    for r in frontier(x for x in done.values() if x["strict"]):
        print(r["params"], r["a"], r["t"], r["pin"])


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("module", nargs="+")
    p.add_argument("--jobs", type=int, default=8)
    args = p.parse_args()
    for m in args.module:
        screen(m, args.jobs)
