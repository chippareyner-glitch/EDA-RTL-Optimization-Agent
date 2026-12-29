"""Reproduce the measured-pool optimum, always using a single RTL for all metrics."""

from pathlib import Path
import argparse

from run13 import STA, FAMILIES, OUT, parent
import final12 as old
from log13 import archive_journal
import final6 as common
from weighted import RESULTS, final4

PROFILE = "l13_best"
ARCHIVE = RESULTS / "l13_screen.jsonl"
REPORT = RESULTS / "l13_sta.json"
FOLDER = STA / "l13"


def catalog():
    yield from common.published(old.REPORT, old.PROFILE)
    yield from old.catalog()
    yield from final4.read(ARCHIVE)


def rtl(row):
    i = row["case"]
    if row["family"] == old.PROFILE:
        s = parent(i)
        if common.digest(s) != row["hash"]:
            raise ValueError(f"Changed parent for case {i}")
        return s
    if row["family"] not in FAMILIES:
        return old.rtl(row)
    return common.render(row, FAMILIES)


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
        (dest / "l13_sensitivity.json").write_text(json.dumps(data, indent=2) + "\n")
        return
    if args.export:
        common.export(FAMILIES, FOLDER, OUT, ARCHIVE)
    elif args.check:
        common.audit(final4.read(ARCHIVE), FAMILIES, FOLDER)
    if args.export or args.check:
        archive_journal(final4.read(ARCHIVE), RESULTS / "l13_lessons.json", args.check)
    dest = args.out or (STA if args.check else OUT / "rebuilt")
    common.publish(catalog(), rtl, PROFILE, dest, args.check)


if __name__ == "__main__":
    main()
