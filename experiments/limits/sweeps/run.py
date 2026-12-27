"""Run one or more families or summarize a completed local search."""

import argparse
import csv
import json
from pathlib import Path
import subprocess
import sys
from explore import WORK, BASE

FAMILIES = {
    1: {"barrel": "small barrel", "shift": "shift"},
    2: {
        "round": "small round",
        "roundx": "rounding",
        "prefix": "round_prefix",
        "sparse": "sparse",
        "modes": "modes",
    },
    3: {"sub": "explore sub", "sub2": "sub2", "sub3": "sub3", "tune_sub": "tune_sub"},
    4: {"div": "div16"},
    5: {"accu": "explore accu", "accel": "accel", "compact_acc": "compact_acc"},
    6: {"lifo": "lifo", "compact": "compact_stack"},
    7: {"pipe": "pipeline", "fast": "pipe_fast", "parallel": "parallel_sum", "packed": "packed"},
    8: {"radix": "radix", "radix_fast": "radix_fast"},
}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("ids", nargs="*", type=int, default=list(FAMILIES))
    parser.add_argument("--collect-only", action="store_true")
    parser.add_argument("--csv", type=Path, default=WORK / "screen.csv")
    args = parser.parse_args()
    rows = []
    for i in args.ids:
        a, d = BASE[i]
        for name, cmd in FAMILIES[i].items():
            if not args.collect_only:
                module, *params = cmd.split()
                subprocess.run(
                    [sys.executable, str(Path(__file__).with_name(module + ".py")), *params], check=True
                )
            folder = WORK / name
            keys = set()
            for line in (folder / "results.jsonl").read_text().splitlines():
                cost, area, delay, key = json.loads(line)
                if key in keys or not (folder / (key + ".v")).is_file():
                    raise ValueError(f"Bad candidate record {name}/{key}")
                keys.add(key)
                rows.append((i, name, key, area, delay, cost, int(area < a and delay <= d)))
    args.csv.parent.mkdir(parents=True, exist_ok=True)
    with args.csv.open("w", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(
            ["case", "family", "variant", "area_um2", "delay_ps", "screen_cost", "ppa_only_pass"]
        )
        writer.writerows(rows)
    print(
        f"{len(rows)} screened, {sum(r[-1] for r in rows)} meet primary PPA bounds before verification"
    )


if __name__ == "__main__":
    main()
