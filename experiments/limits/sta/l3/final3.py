"""Freeze the measured RTL parameters, reconstruct the finalists and compare their exact metrics."""

import argparse, json, importlib
from hashlib import sha256
from explore3 import OUT, REFERENCE, STA
from portfolio import optimize, raw
from finalists import clean
from pathlib import Path
from robust import solve

ARCHIVE = STA.parent / "results/l3_screen.jsonl"
REPORT = STA.parent / "results/l3_sta.json"
FAMILIES = (
    "acc5",
    "balance3",
    "carry2",
    "decoder",
    "packed6",
    "pair1",
    "reuse3",
    "segments7",
    "skip3",
    "split7",
    "stack_ports",
    "step8",
)


def render(r):
    family = r["family"]
    if family not in FAMILIES:
        raise ValueError(family)
    module = importlib.import_module(family)
    s = module.build(*r["params"])
    if sha256(s.encode()).hexdigest() != r["hash"]:
        raise ValueError(f"Changed generator: {family}, {r['params']}")
    return s


def export():
    rows = []
    counts = {k: 0 for k in FAMILIES}
    for r in raw():
        if r["family"] not in FAMILIES:
            continue
        render(r)
        counts[r["family"]] += 1
        rows.append({k: r[k] for k in ("case", "family", "params", "hash", "metrics")})
    for family, count in counts.items():
        expected = {
            sha256(v.encode()).hexdigest() for params, v in importlib.import_module(family).generate()
        }
        if expected != {r["hash"] for r in rows if r["family"] == family}:
            raise ValueError(f"Incomplete family: {family} ({count}/{len(expected)})")
    rows.sort(key=lambda x: (x["case"], x["family"], x["hash"]))
    ARCHIVE.write_text("".join(json.dumps(r, separators=(",", ":")) + "\n" for r in rows))
    print(counts, len(rows))


def select():
    rows = list(map(json.loads, ARCHIVE.read_text().splitlines()))
    f = optimize(rows)
    return {
        "l3_dense": f[0],
        "l3_area": solve(rows, "area", 18.5, 18.55),
        "l3_joint": solve(rows, "delay", 20, 20.1),
        "l3_fast": next(r for r in reversed(f) if r["a"] >= 17.0),
    }


def rtl(i, r):
    if r["family"] in REFERENCE["mean_gain_pct"]:
        text = (STA / r["family"] / f"case{i}.v").read_text()
        if sha256(text.encode()).hexdigest() != r["hash"]:
            raise ValueError("Stale L2 design")
        return text
    text = render(r)
    if i in (2, 5, 7, 8):
        text = clean(i, text)
    return "\n".join(line.rstrip() for line in text.strip().splitlines()) + "\n"


def write_or_check(profiles, dest, check):
    for name, entry in profiles.items():
        if not check:
            (dest / name).mkdir(exist_ok=True, parents=True)
        print(
            name, *(round(entry[k], 5) for k in ["a", "t", "pin"]), [r["family"] for r in entry["p"]]
        )
        for i, row in enumerate(entry["p"], 1):
            s = rtl(i, row)
            path = dest / name / f"case{i}.v"
            if check:
                if path.read_text() != s:
                    raise ValueError(f"Changed RTL: {path}")
            else:
                path.write_text(s)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--export", action="store_true", help="Archive all completed local sweeps")
    p.add_argument("--check", action="store_true")
    p.add_argument("--out", type=Path)
    args = p.parse_args()
    if args.export:
        export()
    write_or_check(select(), args.out or (STA if args.check else OUT / "rebuilt"), args.check)
