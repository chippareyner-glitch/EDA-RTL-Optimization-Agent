"""Reproducible, API-free public-set evaluation with two synthesis front ends."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from hashlib import sha256
import argparse
import json
from pathlib import Path
import re
from statistics import mean
import subprocess
import sys
import time

from config_local import GOLD, HERE, LIB, ROOT, TOP, WORK

sys.path.insert(0, str(ROOT))
from stress import stimulus
from prove_stack import prove as stack_proof
from prove_radix import prove as radix_proof
from src.tools.equiv_checker import EquivalenceChecker
from src.tools.formal_checker import FormalChecker, output_ports
from src.tools.synth_evaluator import SynthEvaluator, parse_abc_stime
from src.tools.yosys_runner import run_yosys, yosys_path
from src.workflow.state import ppa_cost, sta_verdict

OVERRIDES = {2: ("DAT_WIDTH", 16), 3: ("N", 24), 7: ("DATA_WIDTH", 32)}


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def secondary(path, top, work, binary):
    # Keep the exact same FF mapping, Liberty library and ABC script.
    script = (
        (ROOT / "yosys/synth.ys")
        .read_text()
        .replace(
            "synth -flatten -top @TOP@ -noabc", "proc\nflatten\nopt\nmemory_map\nopt\ntechmap\nopt"
        )
    )
    script = (
        script.replace("@RTL@", yosys_path(path))
        .replace("@TOP@", top)
        .replace("@LIB@", yosys_path(LIB))
    )
    log = run_yosys(script, work, name="alternate", timeout=45, yosys_bin=binary)
    area = json.loads((work / "area.json").read_text())["modules"]["\\" + top]["area"]
    delay = parse_abc_stime(log)["delay_ps"]
    if not area or not delay:
        raise ValueError(f"{path}: incomplete mapping")
    return dict(area=area, delay_ps=delay)


def measure(path, top, work, binary):
    m = SynthEvaluator(liberty=LIB, yosys_bin=binary).evaluate(path, top, work / "synth")
    t = json.loads((work / "synth/timing_summary.json").read_text())
    if not m.delay_ps or not m.area:
        raise ValueError(f"{path}: incomplete mapping")
    return {
        "sha256": digest(path),
        "synth": {**asdict(m), "ff": t["seq_cells"]},
        "alternate": secondary(path, top, work / "alternate", binary),
    }


def verify_override(i, gold, cand, work):
    key, width = OVERRIDES[i]
    top = TOP[i]
    script = ""
    for label, p in [("original", gold), ("candidate", cand)]:
        script += f"""read_verilog -sv {yosys_path(p)}
chparam -set {key} {width} {top}
hierarchy -check -top {top}
proc
flatten
memory_map
opt_dff -keepdc
opt_clean
rename {top} {label}
design -stash {label}_design
"""
    seq = "async2sync\n" if i == 7 else ""
    mode = "-tempinduct -set-init-undef -maxsteps 8" if i == 7 else ""
    script += f"""design -copy-from original_design original
design -copy-from candidate_design candidate
miter -equiv -flatten original candidate cmp
hierarchy -top cmp
{seq}opt_expr -keepdc
opt_merge
opt_clean
sat -verify {mode} -set-def-inputs -prove trigger 0 cmp
"""
    log = run_yosys(script, work, name="parameters", timeout=60)
    if "SUCCESS!" not in log:
        raise RuntimeError(f"{top}: unproven override")
    tb = (GOLD / f"tb/case{i}_tb.v").read_text()
    tb = tb.replace(f"{top} dut(", f"{top} #(.{key}({width})) dut(")
    if i == 2:
        tb = tb.replace("[23:0]", "[15:0]").replace("24'd0", "16'd0")
    elif i == 3:
        tb = re.sub(r"\[31:0\] ([abc]);", r"[23:0] \1;", tb).replace("32'd0", "24'd0")
    else:
        tb = tb.replace("[63:0]", "[31:0]").replace("[64:0]", "[32:0]").replace("64'd0", "32'd0")
        tb = re.sub(r"add[ab]\[63:32\] = rnd;", "", tb)
    if f".{key}({width})" not in tb:
        raise RuntimeError("Parameter not applied to TB")
    stim = work / "stim.v"
    stim.write_text(tb)
    simulate(gold, cand, top, stim, work / "sim", 0xCAFEBABE)
    return f"{key}={width} SAT + simulation PASS"


def simulate(gold, cand, top, tb, work, seed):
    ok, msg = EquivalenceChecker(timeout=60).verify(
        gold, cand, top, tb_path=tb, work_dir=work, seed=seed
    )
    if not ok:
        raise RuntimeError(f"{top} seed {seed}: {msg}")


def verify(i, gold, cand, work):
    top = TOP[i]
    outputs = output_ports(gold, cand, top)
    if re.search(r"\b\w+_X\d+\b|\$lut\b", cand.read_text()):
        raise ValueError(f"{top}: technology-dependent cells")
    if i in (6, 8):
        ok, msg = (stack_proof if i == 6 else radix_proof)(cand, work / "formal")
    else:
        ok, msg = FormalChecker(timeout=90).verify(gold, cand, top, work / "formal")
    if not ok:
        raise RuntimeError(f"{top} proof: {msg}")
    seeds = [0xDEADBEEF, 0x12345678]
    for seed in seeds:
        simulate(gold, cand, top, GOLD / f"tb/case{i}_tb.v", work / f"sim{seed}", seed)
    extra, title = stimulus(i, work)
    simulate(gold, cand, top, extra, work / "stress", 0x5A17BEEF)
    evidence = {
        "stress": title,
        "outputs": outputs,
        "formal": msg,
        "vcd_seeds_passed": [hex(s) for s in seeds],
    }
    if i in OVERRIDES:
        evidence["override"] = verify_override(i, gold, cand, work / "override")
    return evidence


def compare(row, kind):
    data = {}
    for flow in ("synth", "alternate"):
        base = row["original"][flow]
        cand = row[kind][flow]
        data[flow] = {x: round(100 * (1 - cand[x] / base[x]), 5) for x in ("area", "delay_ps")}
        data[flow]["cost"] = ppa_cost(cand, base)
    data["mean"] = {
        x: mean(data[f][x] for f in ("synth", "alternate")) for x in ("area", "delay_ps", "cost")
    }
    return data


def run(i, args):
    start = time.monotonic()
    work = WORK / args.tag / f"case{i}"
    top = TOP[i]
    gold = GOLD / f"case{i}/rtl.v"
    cand = args.cases / f"case{i}.v"
    row = {"case": i, "top": top}
    for label, path in [("original", gold), ("candidate", cand)]:
        row[label] = measure(path, top, work / label, args.mapper)
    if args.reference:
        row["reference"] = measure(args.reference / f"case{i}.v", top, work / "reference", args.mapper)
        row["reference_gain"] = compare(row, "reference")
    row["gain"] = compare(row, "candidate")
    if not args.measure_only:
        row["verification"] = verify(i, gold, cand, work / "verify")
        row["accepted"] = sta_verdict(
            row["original"]["synth"], row["candidate"]["synth"], equivalent=True
        )["accepted"]
        row["alternate_accepted"] = sta_verdict(
            row["original"]["alternate"], row["candidate"]["alternate"], equivalent=True
        )["accepted"]
    row["elapsed_s"] = round(time.monotonic() - start, 2)
    (work / "results.json").write_text(json.dumps(row, indent=2) + "\n")
    print(
        i,
        top,
        row["candidate"]["synth"],
        row["gain"]["synth"],
        row.get("accepted", "metrics only"),
        flush=True,
    )
    return row


def main():
    p = argparse.ArgumentParser()
    p.add_argument("ids", type=int, nargs="*", default=list(range(1, 9)))
    p.add_argument("--cases", type=Path, default=HERE / "cases")
    p.add_argument("--tag", default="bench")
    p.add_argument("--reference", type=Path)
    p.add_argument("--mapper", default="yosys")
    p.add_argument("--measure-only", action="store_true")
    p.add_argument("--jobs", type=int, default=4)
    p.add_argument("--save", type=Path)
    p.add_argument("--strict-both", action="store_true", help="Gate on both front ends")
    args = p.parse_args()
    if len(set(args.ids)) != len(args.ids) or not all(1 <= i <= 8 for i in args.ids):
        p.error("Select unique cases 1 through 8.")
    if not re.fullmatch(r"[a-zA-Z0-9_-]+", args.tag):
        p.error("Use a simple work directory name for --tag.")
    if args.strict_both and args.measure_only:
        p.error("--strict-both requires verification")
    with ThreadPoolExecutor(args.jobs) as pool:
        rows = list(pool.map(lambda i: run(i, args), args.ids))
    summary = {}
    for key in (["gain", "reference_gain"] if args.reference else ["gain"]):
        summary[key] = {
            f: {x: round(mean(r[key][f][x] for r in rows), 6) for x in ("area", "delay_ps", "cost")}
            for f in ("synth", "alternate", "mean")
        }
    print(json.dumps(summary, indent=2))
    report = {
        "yosys": subprocess.check_output([args.mapper, "-V"], text=True).strip(),
        "liberty_sha256": digest(LIB),
        "synth_sha256": digest(ROOT / "yosys/synth.ys"),
        "summary": summary,
        "rows": rows,
    }
    out = args.save or WORK / args.tag / "summary.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2) + "\n")
    if not args.measure_only and not all(r["accepted"] for r in rows):
        raise SystemExit("Primary area/timing guard failed")
    if args.strict_both and not all(r["alternate_accepted"] for r in rows):
        raise SystemExit("Alternate area/timing guard failed")


if __name__ == "__main__":
    main()
