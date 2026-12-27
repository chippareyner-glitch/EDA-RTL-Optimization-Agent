"""Archive newly measured candidates and reproduce portfolios with L3 as control."""

import argparse
import importlib
import json
from hashlib import sha256
from pathlib import Path

from run4 import STA, OUT, REFERENCE
import final3
from finalists import clean
from portfolio import natives, optimize
from robust import solve

ARCHIVE = STA.parent / "results/l4_screen.jsonl"
REPORT = STA.parent / "results/l4_sta.json"
FAMILIES = (
    "bank6",
    "bypass2",
    "dual5",
    "focus5",
    "fold8",
    "gray5",
    "merge5",
    "mixed4",
    "packed8",
    "phase5",
    "polar7",
    "qualify8",
    "rails1",
    "reset6",
    "share1",
    "sign3",
    "slot6",
    "taps2",
    "top5",
    "zeros3",
)


def render(r):
    name = r["family"]
    if name not in FAMILIES:
        raise ValueError(name)
    module = importlib.import_module(name)
    s = module.build(*r["params"])
    if sha256(s.encode()).hexdigest() != r["hash"] or module.CASE != r.get("case", module.CASE):
        raise ValueError(f"Stale {name} parameters or hash")
    return s


def read(path):
    return map(json.loads, path.read_text().splitlines())


def local(partial=False):
    for name in FAMILIES:
        path = OUT / name / "rows.jsonl"
        if partial and not path.exists():
            continue
        rows = list(read(path))
        if not partial:
            module = importlib.import_module(name)
            expected = {sha256(s.encode()).hexdigest() for k, s in module.generate()}
            found = {r["hash"] for r in rows}
            if expected != found or len(rows) != len(found):
                raise ValueError(f"Incomplete or stale cache for {name}")
        for r in rows:
            if not partial:
                render(r)
            yield {k: r[k] for k in ("case", "family", "params", "hash", "metrics")}


def export():
    rows = sorted(local(), key=lambda x: (x["case"], x["family"], x["hash"]))
    ARCHIVE.write_text("".join(json.dumps(r, separators=(",", ":")) + "\n" for r in rows))
    print("New measurements", len(rows), "unique", len({r["hash"] for r in rows}))


def pool(new):
    # Equal measurements are interchangeable for all three objectives.
    # Favor the earlier implementation on an exact six-number tie.
    seen = set()
    rows = []
    for r in [*natives(), *read(final3.ARCHIVE), *new]:
        m = r["metrics"]
        if len(m) != 2 or any(len(v) != 3 or min(v) <= 0 for v in m):
            raise ValueError("Malformed measurement")
        key = (r["case"], *m[0], *m[1])
        if key not in seen and r["family"] not in REFERENCE["mean_gain_pct"]:
            rows.append(r)
        seen.add(key)
    # optimize() and solve() inject L2 natives internally.
    return rows


def select(new=None):
    rows = pool(read(ARCHIVE) if new is None else new)
    f = optimize(rows)
    print("Frontier", len(f), "fastest", f[-1]["a"], f[-1]["t"])
    return {
        "l4_dense": f[0],
        "l4_compact": solve(rows, "area", 19, 19),
        "l4_area": solve(rows, "area", 18.5, 18.55),
        "l4_joint": solve(rows, "delay", 20, 20.1),
        "l4_fast": next(q for q in reversed(f) if q["a"] >= 17),
    }


def rtl(i, r):
    if r["family"] not in FAMILIES:
        return final3.rtl(i, r)
    s = render(r)
    if i in (2, 4, 7, 8):
        s = clean(i, s)
    if i == 5:
        s = s.replace(
            "    reg [1:0]",
            """    // Only phase zero may stall. In an active phase both operands pass.
    // A four-byte sum is at most 1020, so the top bit can rise only once.
    reg [1:0]""",
            1,
        )
    return "\n".join(line.rstrip() for line in s.strip().splitlines()) + "\n"


def write_or_check(profiles, dest, check):
    for name, q in profiles.items():
        print(name, *(round(q[k], 5) for k in ("a", "t", "pin")), [r["family"] for r in q["p"]])
        if not check:
            (dest / name).mkdir(parents=True, exist_ok=True)
        for i, r in enumerate(q["p"], 1):
            path = dest / name / f"case{i}.v"
            s = rtl(i, r)
            if check:
                if s != path.read_text():
                    raise ValueError(f"Changed RTL {path}")
            else:
                path.write_text(s)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--export", action="store_true")
    p.add_argument("--check", action="store_true")
    p.add_argument("--out", type=Path)
    args = p.parse_args()
    if args.export:
        export()
    write_or_check(select(), args.out or (STA if args.check else OUT / "rebuilt"), args.check)
