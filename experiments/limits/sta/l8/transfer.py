"""Exercise a generic optimizer rule on synthetic shifts and compare two agent reports."""

import argparse
from dataclasses import asdict
from hashlib import sha256
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))
from src.optimizer.rtlil_arith import generate_rtlil_candidate
from src.tools.formal_checker import FormalChecker
from src.tools.synth_evaluator import SynthEvaluator
from src.workflow.state import improves, ppa_cost

MODE = "shared-shift-decode"


def trial(folder, k, style):
    width = 1 << k
    name = f"shift_{width}_{style}"
    work = folder / name
    work.mkdir(parents=True, exist_ok=True)
    src = f"module {name}(output [{width-1}:0] dest, input [{k-1}:0] step, input [{width-1}:0] payload);\n"
    if style == "slices":
        # Extra implementation used only after choosing the control pairs.
        # Non-ANSI ports, bitwise muxes, even stages before odd stages.
        src = f"module {name}(dest,step,payload);\noutput [{width-1}:0] dest;\ninput [{k-1}:0] step;\ninput [{width-1}:0] payload;\n"
        word = "payload"
        for i in [*range(0, k, 2), *range(1, k, 2)]:
            src += f"wire [{width-1}:0] line{i};\n"
            for j in range(width):
                pos = j + (1 << i)
                alt = f"{word}[{pos}]" if pos < width else "1'b0"
                src += f"assign line{i}[{j}] = step[{i}] ? {alt} : {word}[{j}];\n"
            word = f"line{i}"
    elif style == "stages":
        word = "payload"
        for i in reversed(range(k)):
            src += f"wire [{width-1}:0] tmp{i} = step[{i}] ? ({word} >> {1<<i}) : {word};\n"
            word = f"tmp{i}"
    else:
        word = "payload >> step"
    src += f"assign dest = {word};\nendmodule\n"
    gold, opt = work / "original.v", work / "rewrite.v"
    gold.write_text(src)
    opt.write_text(generate_rtlil_candidate(src, src, name, MODE, work / "gen"))
    ok, proof = FormalChecker(timeout=90).verify(gold, opt, name, work / "formal")
    if not ok:
        raise ValueError(proof)
    ev = SynthEvaluator()
    base = asdict(ev.evaluate(gold, name, work / "old"))
    cand = asdict(ev.evaluate(opt, name, work / "new"))
    return dict(
        top=name,
        baseline=base,
        candidate=cand,
        proof=proof,
        original_sha256=sha256(gold.read_bytes()).hexdigest(),
        candidate_sha256=sha256(opt.read_bytes()).hexdigest(),
        gain_pp=round(100 * (ppa_cost(base, base) - ppa_cost(cand, base)), 5),
        accepted_over_input=improves(cand, base, base),
    )


def compare(before, after):
    def read(p):
        (report,) = p.glob("case*/runs/*/report.json")
        info = json.loads(report.read_text())
        selected = {
            key: info[key]
            for key in (
                "backend",
                "api_attempts",
                "source_sha256",
                "final_sha256",
                "baseline",
                "final",
                "final_checks",
            )
        }
        selected["gain_pp"] = round(
            100
            * (
                ppa_cost(info["baseline"], info["baseline"])
                - ppa_cost(info["final"], info["baseline"])
            ),
            5,
        )
        selected["rule"] = [
            {key: r.get(key) for key in ("source", "accepted", "verified", "metrics")}
            for r in info["rounds"]
            if r["source"] == MODE
        ]
        return selected

    a, b = read(before), read(after)
    if (
        any(a[key] != b[key] for key in ("backend", "source_sha256", "baseline"))
        or a["rule"]
        or not b["rule"]
    ):
        raise ValueError("Expected matching runs before and after integrating the rule")
    return {"before": a, "after": b}


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--work", type=Path, default=ROOT / "output/limits/alignment/l8/transfer")
    p.add_argument("--save", type=Path)
    p.add_argument("--after", type=Path)
    args = p.parse_args()
    rows = []
    for k in range(3, 7):
        for style in ["operator", "stages", "slices"]:
            r = trial(args.work.resolve(), k, style)
            rows.append(r)
            print(r["top"], r["gain_pp"], r["accepted_over_input"], flush=True)
    data = {
        "synthetic": rows,
        "agent": compare(args.work / "before", args.after or args.work / "after"),
    }
    (args.save or args.work / "transfer.json").write_text(json.dumps(data, indent=2) + "\n")
