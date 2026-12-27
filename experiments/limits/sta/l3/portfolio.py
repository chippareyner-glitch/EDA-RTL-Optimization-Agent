"""Select a nondominated set across all eight circuits, using the L2 result as the control."""

import json
from explore3 import OUT, REFERENCE
from shortlist import frontier, gains


def natives():
    for name in REFERENCE["mean_gain_pct"]:
        for row in REFERENCE["rows"]:
            item = row[name]
            yield dict(
                case=row["case"], family=name, params=[], hash=item["sha256"], metrics=item["flows"]
            )


def raw():
    for path in sorted(OUT.glob("*/rows.jsonl")):
        yield from map(json.loads, path.read_text().splitlines())


def optimize(new):
    options = {i: [] for i in range(1, 9)}
    for r in [*natives(), *new]:
        i = r["case"]
        base = REFERENCE["rows"][i - 1]["original"]["flows"]
        if any(
            x >= y for z, b in zip(r["metrics"], base, strict=True) for x, y in zip(z, b, strict=True)
        ):
            continue
        a, t, pin = gains(r["metrics"], base)
        options[i].append(
            dict(**{k: r[k] for k in ("family", "params", "hash", "metrics")}, a=a, t=t, pin=pin)
        )
    f = [dict(a=0, t=0, pin=0, p=[])]
    for i, opts in options.items():
        order = sorted(opts, key=lambda r: (-r["pin"], r["hash"]))
        small = list(frontier(order))
        f = list(
            frontier(
                dict(
                    a=q["a"] + r["a"] / 8,
                    t=q["t"] + r["t"] / 8,
                    pin=q["pin"] + r["pin"] / 8,
                    p=q["p"] + [r],
                )
                for r in small
                for q in f
            )
        )
    return f


if __name__ == "__main__":
    f = optimize(raw())
    for target in [18.65, 18.55, 18.5, 18.25, 18, 17.5, 17.1, 17, 16, 15, 13]:
        row = next((r for r in reversed(f) if r["a"] >= target), None)
        if row:
            print(
                target,
                round(row["a"], 3),
                round(row["t"], 3),
                round(row["pin"], 3),
                " ".join(r["family"] + "".join(map(str, r["params"])) for r in row["p"]),
            )
