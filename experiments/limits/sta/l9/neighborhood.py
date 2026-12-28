"""Test nearby comparison cuts and polarity patterns for the same generic generator."""

import argparse
import json
from itertools import product
from pathlib import Path

import calibrate
from calibrate import OUT, settings
from polish import experiment


def additional():
    tried = set(settings())
    for g, f in ((5, 4), (4, 2), (5, 1)):
        for h, p in product(range(10, 17), range(16)):
            q = (g, f, h, p, 0)
            if q not in tried:
                yield q


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--work", type=Path, default=OUT / "neighbors")
    p.add_argument("--jobs", type=int, default=8)
    p.add_argument("--out", type=Path)
    args = p.parse_args()
    folder = args.work.resolve()
    target = args.out or folder
    raw = calibrate.calibrate(folder, args.jobs, additional())
    (target / "l9_neighbors.json").write_text(json.dumps(raw, indent=2) + "\n")
    polished = experiment(folder, args.jobs, raw)
    (target / "l9_neighbors_polished.json").write_text(json.dumps(polished, indent=2) + "\n")
