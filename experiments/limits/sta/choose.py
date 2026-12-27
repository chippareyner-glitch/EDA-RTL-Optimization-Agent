"""Exact discrete Pareto frontier over the remeasured shortlist (before proof)."""

from shortlist import ROOT, frontier
import json
import argparse
import screen_data


def read(i, folder="pick"):
    if folder is None:
        base, rows = screen_data.load(i)
    else:
        d = ROOT / folder
        base = json.loads((d / f"base{i}.json").read_text())
        rows = list(map(json.loads, (d / f"c{i}.jsonl").read_text().splitlines()))
    for r in rows:
        r["strict"] = all(
            x[0] < y[0] and x[1] < y[1] and x[2] < y[2] for x, y in zip(r["metrics"], base)
        )
    return sorted(
        (r for r in rows if not r["tag"].startswith("delta-")), key=lambda r: (-r["pin"], r["tag"])
    )


def combos(strict=True, folder="pick"):
    choices = [dict(a=0, t=0, pin=0, picks=[])]
    for i in range(1, 9):
        rows = list(
            frontier(
                r
                for r in read(i, folder)
                if min(r["a"], r["t"], r["pin"]) > 0 and (r["strict"] or not strict)
            )
        )
        if not rows:
            raise ValueError(f"No acceptable candidates for case {i}")
        updated = []
        for c in choices:
            for r in rows:
                updated.append(
                    dict(
                        a=c["a"] + r["a"] / 8,
                        t=c["t"] + r["t"] / 8,
                        pin=c["pin"] + r["pin"] / 8,
                        picks=c["picks"] + [r],
                    )
                )
        choices = list(frontier(updated))
    return choices


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument(
        "--local",
        action="store_true",
        help="Use output from the live remeasurement instead of archived results",
    )
    args = p.parse_args()
    for strict in [False, True]:
        choices = combos(strict, "pick" if args.local else None)
        print(strict, len(choices))
        for floor in [0, 15, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29.9]:
            c = next((c for c in choices if c["t"] >= floor), None)
            if c:
                print(
                    floor,
                    round(c["a"], 3),
                    round(c["t"], 3),
                    round(c["pin"], 3),
                    *[p["tag"] for p in c["picks"]] if floor in (0, 15, 20) else [],
                )
        print("fastest", choices[-1]["a"], choices[-1]["t"])
