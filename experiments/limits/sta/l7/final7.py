"""Reproduce the measured-pool optimum, always using a single RTL for all metrics."""

from pathlib import Path
import argparse

from run7 import STA, FAMILIES, OUT, parent
import final6 as old
from weighted import RESULTS, final4, clean

PROFILE = "l7_best"
ARCHIVE = RESULTS / "l7_screen.jsonl"
REPORT = RESULTS / "l7_sta.json"
FOLDER = STA / "l7"


def catalog():
    yield from old.published(old.REPORT, old.PROFILE)
    yield from old.catalog()
    yield from final4.read(ARCHIVE)


def rtl(row):
    i = row["case"]
    if row["family"] == old.PROFILE:
        s = parent(i)
        if old.digest(s) != row["hash"]:
            raise ValueError(f"Changed parent for case {i}")
        return s
    if row["family"] not in FAMILIES:
        return old.rtl(row)
    s = old.render(row, FAMILIES)
    if i in (2, 3, 7):
        s = clean(i, s)
    if i == 7:
        count = len(row["params"][0])
        s = s.replace(
            "        reg [2:0] valid;",
            f"""        // {count} independent local sums. Group propagates may be registered
        // alongside the sums. The carry correction retains the original latency.
        reg [2:0] valid;""",
        )
    return "\n".join(line.rstrip() for line in s.strip().splitlines()) + "\n"


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--export", action="store_true")
    p.add_argument("--check", action="store_true")
    p.add_argument("--out", type=Path)
    p.add_argument("--sensitivity", action="store_true")
    p.add_argument("--jobs", type=int, default=8)
    args = p.parse_args()
    if args.sensitivity:
        import json
        from sensitivity6 import audit

        data = audit(args.jobs, (old.PROFILE, PROFILE), (old.REPORT, REPORT), OUT)
        dest = args.out or OUT
        dest.mkdir(parents=True, exist_ok=True)
        (dest / "l7_sensitivity.json").write_text(json.dumps(data, indent=2) + "\n")
        return
    if args.export:
        old.export(FAMILIES, FOLDER, OUT, ARCHIVE)
    elif args.check:
        old.audit(final4.read(ARCHIVE), FAMILIES, FOLDER)
    dest = args.out or (STA if args.check else OUT / "rebuilt")
    old.publish(catalog(), rtl, PROFILE, dest, args.check)


if __name__ == "__main__":
    main()
