"""Re-evaluate distinct tradeoffs using both individual pin arcs and an output maximum."""

from mapsta import ROOT, TOP, BIN, GOLD, invoke, mapped, timinglib
from concurrent.futures import ThreadPoolExecutor, as_completed
import re, json, sys, os

FLOWS = ("synth", "generic")
METHODS = ("cell33", "33")


def write_models(d):
    d.mkdir(exist_ok=True, parents=True)
    for k in METHODS:
        (d / f"{k}.v").write_text(timinglib(k))


def design(i, p, flow, libdir, binary=BIN, out=None):
    cmd = mapped(i, p, flow) + "; design -save mapped"
    for k in METHODS:
        cmd += f'; design -load mapped; read_verilog -specify "{libdir}/{k}.v"; check -assert {TOP[i]}; sta {TOP[i]}'
    if out:
        out.mkdir(exist_ok=True, parents=True)
        cmd += "; write_json mapped.json"
        (out / "map.ys").write_text(cmd.replace("; ", "\n") + "\n")
    log = invoke(binary, cmd, out)
    if out:
        (out / "map.log").write_text(log)
    if re.search(
        r"has no timing arcs|not recognised|not a black|unknown area|No timing paths|area for cell type .* unknown",
        log,
        re.I,
    ):
        raise ValueError([ln for ln in log.splitlines() if "arning" in ln or "unknown" in ln][:10])
    a = float(re.findall(r"Chip area for module .*: ([\d.]+)", log)[-1])
    ts = list(map(int, re.findall(r"Latest arrival time in .*? is (\d+)", log)))
    if len(ts) != len(METHODS) or min(a, *ts) <= 0:
        raise ValueError("Incomplete STA")
    return [a, *ts]


def gains(p, b):
    return [round(100 * (1 - sum(v) / sum(w)), 5) for v, w in zip(zip(*p), zip(*b))]


def frontier(rows, delay="t"):
    best = -float("inf")
    for row in sorted(rows, key=lambda x: (-x["a"], -x[delay])):
        if row[delay] > best:
            best = row[delay]
            yield row


def picks(rows):
    rows = [r for r in rows if not r["tag"].startswith("delta-")]
    pool = {}

    def add(xs):
        for r in xs:
            pool.setdefault(r["hash"], r)

    add(frontier(r for r in rows if r["a"] > 0 and r["t"] > -5))
    for rate in [0, 0.12, 0.25, 0.42, 0.67, 1.25]:
        rs = [r for r in rows if r["a"] >= 0 and r["t"] >= 0]
        add(sorted(rs, key=lambda r: -r["a"] - rate * r["t"])[:4])
        add(
            sorted(
                (r for r in rs if r["a"] >= 1 and r["t"] >= 10), key=lambda r: -r["a"] - rate * r["t"]
            )[:3]
        )
    return list(pool.values())


def remap(i, rows, folder, mapper=BIN, jobs=9):
    d = ROOT / f"match/c{i}"
    file = folder / f"c{i}.jsonl"
    done = (
        {}
        if not file.exists()
        else {r["hash"]: r for r in map(json.loads, file.read_text().splitlines())}
    )
    base = [design(i, GOLD / f"case{i}/rtl.v", f, folder, mapper) for f in FLOWS]
    (folder / f"base{i}.json").write_text(json.dumps(base))

    def job(row):
        p = d / (row["hash"][:16] + ".v")
        m = [design(i, p, f, folder, mapper) for f in FLOWS]
        a, t, pin = gains(m, base)
        return dict(hash=row["hash"], tag=row["tag"], a=a, t=t, pin=pin, metrics=m)

    with ThreadPoolExecutor(jobs) as pool, file.open("a") as out:
        for fut in as_completed([pool.submit(job, r) for r in rows if r["hash"] not in done]):
            r = fut.result()
            print(json.dumps(r), file=out, flush=True)
            done[r["hash"]] = r
    print(
        i,
        len(done),
        base,
        [
            (r["tag"], round(r["a"], 1), round(r["t"], 1))
            for r in frontier(r for r in done.values() if min(r["a"], r["t"]) > 0)
        ],
        flush=True,
    )


if __name__ == "__main__":
    folder = ROOT / os.environ.get("STA_TAG", "pick")
    write_models(folder)
    for i in list(map(int, sys.argv[1:])) or range(1, 9):
        d = ROOT / f"match/c{i}"
        remap(i, picks(list(map(json.loads, (d / "rows.jsonl").read_text().splitlines()))), folder)
