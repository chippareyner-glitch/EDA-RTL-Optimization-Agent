"""Remeasure L2 divider candidates whose pin-delay upper bound can reach the leader."""

import csv
import json
from hashlib import sha256
from div16 import div
from div_low import build as compare
from toggle import build as delta
from screen_data import ARCHIVE
from weighted import baseline, final4, score, optimistic_flows

CASE = 4


def build(tag):
    family, args = tag.split("-", 1)
    return {"bitdelta": delta, "compare": compare, "div": div}[family](
        *map(int, args.replace("_", "-").split("-"))
    )


def generate():
    base = baseline(CASE)
    prior = json.loads(final4.REPORT.read_text())
    case = prior["rows"][CASE - 1]
    bound = max(score(case[name]["flows"], base) for name in prior["mean_gain_pct"])
    with ARCHIVE.open() as f:
        for r in csv.DictReader(f):
            if int(r["case"]) != CASE or r["synth_cell_ps"]:
                continue
            if score(optimistic_flows(r), base) < bound:
                continue
            tag = r["variant"]
            v = build(tag)
            if sha256(v.encode()).hexdigest() != r["sha256"]:
                raise ValueError(tag)
            yield (tag,), v
