"""Cross-check the actual agent artifacts on the same STA protocol used for the search."""

import argparse
import json
import subprocess
from pathlib import Path

from run9 import OUT
from bench import digest, verify
from shortlist import write_models, design, BIN, GOLD, FLOWS, METHODS
from mapsta import LIB
from weighted import score, REFERENCE, RESULTS
from transfer9 import MODES, EXTRA


def remeasure(folder, extended=False):
    work = folder / ("extended_sta" if extended else "sta")
    write_models(work)
    metadata = dict(
        mapper=subprocess.check_output([BIN, "-V"], text=True).strip(),
        liberty_sha256=digest(LIB),
        specify_sha256={m: digest(work / f"{m}.v") for m in METHODS},
        flow_order=list(FLOWS),
    )
    if any(v != REFERENCE[k] for k, v in metadata.items()):
        raise ValueError("Different STA protocol")
    original = GOLD / "case3/rtl.v"
    paths = {"original": original}
    for key, tag in (("before", "before"), ("after", "extended" if extended else "both")):
        (report,) = (folder / tag).glob("case3/runs/*/report.json")
        data = json.loads(report.read_text())
        opt = report.parent / "optimized.v"
        if data["source_sha256"] != digest(original) or data["final_sha256"] != digest(opt):
            raise ValueError("Unexpected input or output hash")
        paths[key] = opt
        for row in data["rounds"]:
            if row["source"] in MODES + EXTRA:
                paths[row["source"]] = report.parent / f'round_{row["round"]}/candidate.v'

    rows = {}
    ref = REFERENCE["rows"][2]["original"]["flows"]
    for label, path in paths.items():
        w = work / label
        flows = [design(3, path, f, work, BIN, w / f) for f in FLOWS]
        if label == "original" and flows != ref:
            raise ValueError("Baseline changed")
        entry = dict(sha256=digest(path), flows=flows, gain_pp=round(float(score(flows, ref)), 6))
        print(label, flows, entry["gain_pp"], flush=True)
        if label != "original":
            entry["proof"] = verify(3, original, path, w / "verify")
        rows[label] = entry
    result = dict(**metadata, rows=rows)
    if extended:
        # Compare only the current run and its original input. "before" is a reference.
        options = ["original", "after", *MODES, *EXTRA]
        selected = max(options, key=lambda k: score(rows[k]["flows"], ref))
        (work / "selected.v").write_bytes(paths[selected].read_bytes())
        result["selected"] = selected
        result["deliveries"] = {k: paths[k].read_text() for k in ("after", selected)}
        print("selected", selected, rows[selected]["gain_pp"], flush=True)
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--work", type=Path, default=OUT / "transfer")
    p.add_argument("--save", type=Path)
    p.add_argument("--extended", action="store_true")
    p.add_argument("--restore", type=Path, help="Extract both verified outputs into a new directory")
    args = p.parse_args()
    if args.restore:
        from hashlib import sha256

        data = json.loads((RESULTS / "l9_extended_sta.json").read_text())
        args.restore.mkdir(parents=True, exist_ok=False)
        for label, name in (("after", "local.v"), (data["selected"], "sta.v")):
            payload = data["deliveries"][label].encode()
            if sha256(payload).hexdigest() != data["rows"][label]["sha256"]:
                raise ValueError(f"Corrupt artifact for {label}")
            (args.restore / name).write_bytes(payload)
        raise SystemExit(0)
    result = remeasure(args.work.resolve(), args.extended)
    name = "extended_sta.json" if args.extended else "transfer_sta.json"
    (args.save or args.work / name).write_text(json.dumps(result, indent=2) + "\n")
