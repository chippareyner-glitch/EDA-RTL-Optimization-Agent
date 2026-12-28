"""Exercise a generic optimizer rule on synthetic conditional arithmetic and compare two agent reports."""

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

MODES = ("share-carry-borrow", "share-borrow-compare")
EXTRA = ("short-carry-bypass", "map-carry-bypass")


def trial(folder, width, style, mode):
    name = f"route_{width}_{style}"
    work = folder / mode / name
    work.mkdir(parents=True, exist_ok=True)
    w = width - 1
    sign = "hi ? x_sign : y_sign"
    if style == "clear":
        sign = "equal_sign ? y_sign : ((hi ? x_sign : y_sign) & (|plus))"
    src = f"""module {name}(right, out_word, left);
input [{w}:0] right, left;
output [{w}:0] out_word;
wire x_sign=left[{w}], y_sign=right[{w}];
wire [{w-1}:0] lhs=left[{w-1}:0], rhs=right[{w-1}:0];
wire hi=lhs>rhs, equal_sign=x_sign==y_sign;
wire [{w-1}:0] plus=rhs+lhs;
assign out_word[{w-1}:0] = equal_sign ? (lhs-rhs) : plus;
assign out_word[{w}] = {sign};
endmodule
"""
    gold, opt = work / "original.v", work / "rewrite.v"
    gold.write_text(src)
    opt.write_text(generate_rtlil_candidate(src, src, name, mode, work / "gen"))
    ok, proof = FormalChecker(timeout=90).verify(gold, opt, name, work / "formal")
    if not ok:
        raise ValueError(proof)
    ev = SynthEvaluator()
    base = asdict(ev.evaluate(gold, name, work / "old"))
    cand = asdict(ev.evaluate(opt, name, work / "new"))
    return dict(
        top=name,
        mode=mode,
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
            if r["source"] in MODES + EXTRA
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
    p.add_argument("--work", type=Path, default=ROOT / "output/limits/alignment/l9/transfer")
    p.add_argument("--save", type=Path)
    p.add_argument(
        "--extended",
        action="store_true",
        help="Test the two additional rules and read the four-rule agent report",
    )
    p.add_argument("--jobs", type=int, default=2)
    p.add_argument("--trials-only", action="store_true")
    p.add_argument("--reuse-trials", action="store_true")
    args = p.parse_args()
    from concurrent.futures import ThreadPoolExecutor

    work = args.work.resolve()
    modes = EXTRA if args.extended else MODES
    tag = "extended" if args.extended else "both"
    cached = work / f"{tag}_trials.json"

    def evaluate(args):
        r = trial(work, *args)
        print(r["top"], r["mode"], r["gain_pp"], r["accepted_over_input"], flush=True)
        return r

    tasks = [
        (k, style, mode)
        for k in (7, 12, 20, 28, 36, 16, 24, 32)
        for style in ("clear", "keep")
        for mode in modes
    ]
    if args.reuse_trials:
        rows = json.loads(cached.read_text())
    else:
        with ThreadPoolExecutor(args.jobs) as workers:
            rows = list(workers.map(evaluate, tasks))
        cached.write_text(json.dumps(rows, indent=2) + "\n")
    if not args.trials_only:
        data = {"synthetic": rows, "agent": compare(work / "before", work / tag)}
        (args.save or work / f"{tag}_transfer.json").write_text(json.dumps(data, indent=2) + "\n")
