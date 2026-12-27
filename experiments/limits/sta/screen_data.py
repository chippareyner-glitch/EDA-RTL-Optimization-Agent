"""Export the screening data and reload it without the intermediate netlists."""

import csv
import json
from hashlib import sha256
from mapsta import HERE, ROOT
from shortlist import FLOWS, gains

ARCHIVE = HERE / "results/sta_screen.csv"


def export(path=ARCHIVE):
    count = short = 0
    with path.open("w", newline="") as out:
        table = csv.writer(out, lineterminator="\n")
        table.writerow(
            [
                "case",
                "variant",
                "sha256",
                *(f"{f}_{k}" for f in FLOWS for k in ("um2", "pin_ps", "cell_ps")),
            ]
        )
        for i in range(1, 9):
            pick = ROOT / "pick" / f"c{i}.jsonl"
            late = {r["hash"]: r["metrics"] for r in map(json.loads, pick.read_text().splitlines())}
            d = ROOT / f"match/c{i}"
            rows = map(json.loads, (d / "rows.jsonl").read_text().splitlines())
            for row in sorted(rows, key=lambda r: (r["tag"], r["hash"])):
                if row["tag"].startswith("delta-"):
                    continue
                h = row["hash"]
                if sha256((d / (h[:16] + ".v")).read_bytes()).hexdigest() != h:
                    raise ValueError(row["tag"])
                metrics = []
                for j, (a, pin) in enumerate(row["metrics"]):
                    cell = ""
                    if h in late:
                        area, cell, delay = late[h][j]
                        if [a, pin] != [area, delay]:
                            raise ValueError(f"Measurement drift: {row['tag']}")
                    metrics.extend([a, pin, cell])
                table.writerow([i, row["tag"], h, *metrics])
                count += 1
                short += int(h in late)
    print(f"{count} screened and {short} rechecked with both models")


def load(i):
    base = json.loads((HERE / "results/native_sta.json").read_text())["rows"][i - 1]["original"][
        "flows"
    ]
    rows = []
    with ARCHIVE.open() as f:
        for r in csv.DictReader(f):
            if int(r["case"]) != i or not r["synth_cell_ps"]:
                continue
            metrics = [
                [float(r[f"{flow}_um2"]), int(r[f"{flow}_cell_ps"]), int(r[f"{flow}_pin_ps"])]
                for flow in FLOWS
            ]
            a, t, pin = gains(metrics, base)
            rows.append(dict(tag=r["variant"], hash=r["sha256"], metrics=metrics, a=a, t=t, pin=pin))
    return base, rows


if __name__ == "__main__":
    export()
