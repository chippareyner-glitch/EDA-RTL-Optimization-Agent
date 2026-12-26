"""Automated benchmark runner for Public Cases 1~8 with Markdown & JSON summary."""

import argparse
import json
from pathlib import Path
import sys

WORKSPACE_ROOT = Path(__file__).resolve().parent.parent
if str(WORKSPACE_ROOT) not in sys.path:
    sys.path.insert(0, str(WORKSPACE_ROOT))

from src.config import OUTPUT_DIR
from src.utils.report_writer import write_benchmark_report
from src.workflow.runner import run_case


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backend", choices=["local", "deepseek", "hybrid"], default="local")
    parser.add_argument("--rounds", type=int, default=None)
    parser.add_argument("--beam", action="store_true",
                        help="Enable parallel multi-seed Pareto Beam Search (ABC + optional mockturtle)")
    parser.add_argument("--no-mockturtle", action="store_true",
                        help="Disable optional EPFL mockturtle (aigverse) operators inside beam search")
    parser.add_argument("--out", type=Path, default=OUTPUT_DIR / "rtlscout_benchmark")
    args = parser.parse_args()

    rounds = args.rounds if args.rounds is not None else (5 if args.backend == "deepseek" else 24)
    case_root = WORKSPACE_ROOT / "opti_demo_repo" / "opti_demo-main" / "case"
    args.out.mkdir(parents=True, exist_ok=True)

    rows = []
    for idx in range(1, 9):
        name = f"case{idx}"
        rtl = case_root / name / "rtl.v"
        tb = case_root / "tb" / f"{name}_tb.v"
        result, run_dir = run_case(
            rtl, args.out / name, tb=tb, backend=args.backend, rounds=rounds,
            beam=args.beam, use_mockturtle=not args.no_mockturtle,
        )
        row = {
            "case": name,
            "top": result["top"],
            "baseline": result["baseline"],
            "final": result["final"],
            "selection": result["selection"],
            "sta_verdict": result.get("sta_verdict"),
            "demo_verdict": result.get("demo_verdict"),
            "runtime_s": result["runtime_s"],
            "prompt_tokens": result["prompt_tokens"],
            "completion_tokens": result["completion_tokens"],
            "meets_depth_limit": result["meets_depth_limit"],
            "report": (run_dir / "report.json").relative_to(args.out.resolve()).as_posix(),
        }
        rows.append(row)
        print(f"[{name}] {result['top']}: {result['baseline']} -> {result['final']} ({result['runtime_s']}s)", flush=True)

    (args.out / "summary.json").write_text(json.dumps(rows, indent=2, ensure_ascii=False), encoding="utf-8")
    md = write_benchmark_report(rows, args.out / "report.md", title=f"Public Cases 1-8 Benchmark ({args.backend})")
    print("\n" + md)
    return 0


if __name__ == "__main__":
    sys.exit(main())
