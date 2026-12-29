"""Command line for arbitrary self-contained RTL and the eight public course cases."""

import argparse
import json
from pathlib import Path
import sys
from uuid import uuid4

from src.config import OUTPUT_DIR, WORKSPACE_ROOT
from src.workflow.runner import run_case


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    inputs = parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument("--rtl", type=Path, help="Self-contained Verilog/SystemVerilog source")
    inputs.add_argument("--public", choices=["all", *map(str, range(1, 9))])
    parser.add_argument("--top")
    parser.add_argument("--tb", type=Path, help="Icarus testbench with __VCD__ and optional __SEED__")
    parser.add_argument("--backend", choices=["deepseek", "local", "hybrid", "agent"], default="local")
    parser.add_argument("--agent-turns", type=int, default=12,
                        help="Max tool-calling turns for --backend agent (default: 12)")
    parser.add_argument("--rounds", type=int, default=None)
    parser.add_argument("--model-rounds", type=int, default=2,
                        help="Extra model rounds after the local budget in hybrid mode (default: 2)")
    parser.add_argument("--experience", type=Path,
                        help="SQLite file for optional cross-design optimization experience")
    parser.add_argument("--no-polish", action="store_true",
                        help="Disable post-model Phase 4 X-safe gate-level refinement")
    parser.add_argument("--no-planner", action="store_true",
                        help="Disable compact JSON structure strategy planner in hybrid mode")
    parser.add_argument("--beam", action="store_true",
                        help="Enable parallel multi-seed Pareto Beam Search (ABC + optional mockturtle)")
    parser.add_argument("--no-mockturtle", action="store_true",
                        help="Disable optional EPFL mockturtle (aigverse) operators inside beam search")
    parser.add_argument("--evaluator", choices=["abc", "sta072"], default="abc",
                        help="PPA evaluator for --backend agent: 'abc' (Yosys 0.33 ABC stime) or 'sta072' (dual-flow Yosys 0.72 native sta)")
    parser.add_argument("--select-mode", choices=["strict", "weighted"], default="strict",
                        help="Selection mode for --backend agent: 'strict' (both metrics non-worsening) or 'weighted' (maximize 0.5*dA+0.3*dD)")
    parser.add_argument("--max-depth", type=int)
    parser.add_argument("--token-limit", type=int, default=64000, help="Per-case model token budget")
    parser.add_argument(
        "--candidate",
        type=Path,
        action="append",
        default=[],
        help="Optionally verify a supplied candidate as an initial round",
    )
    parser.add_argument("--out", type=Path, default=OUTPUT_DIR / "agent")
    args = parser.parse_args()
    rounds = args.rounds if args.rounds is not None else (5 if args.backend == "deepseek" else 24)
    if (rounds < 0 or args.model_rounds < 0 or args.token_limit <= 0
            or (args.max_depth is not None and args.max_depth < 0)):
        parser.error("Invalid iteration count, token budget or depth limit")
    if args.public and (args.top or args.tb or (args.public == "all" and args.candidate)):
        parser.error("Use --rtl for a custom top/TB, or specify one case for --candidate")
    cases = []
    if args.public:
        root = WORKSPACE_ROOT / "opti_demo_repo" / "opti_demo-main" / "case"
        for i in (range(1, 9) if args.public == "all" else [int(args.public)]):
            name = f"case{i}"
            cases.append((name, root / name / "rtl.v", root / "tb" / f"{name}_tb.v"))
    else:
        cases.append((args.rtl.stem, args.rtl, args.tb))
    args.out.mkdir(parents=True, exist_ok=True)
    summary = []
    ok = True
    for name, rtl, tb in cases:
        try:
            if args.backend == "agent":
                from src.optimizer.tool_agent import run_tool_agent_case

                result, directory = run_tool_agent_case(
                    rtl,
                    args.out / name,
                    top=args.top,
                    tb_path=tb,
                    max_turns=args.agent_turns,
                    token_limit=args.token_limit,
                    max_depth=args.max_depth,
                    use_mockturtle=not args.no_mockturtle,
                    evaluator=args.evaluator,
                    selection_mode=args.select_mode,
                    experience_path=args.experience,
                )
                row = {
                    k: result[k]
                    for k in (
                        "top",
                        "mode",
                        "evaluator",
                        "selection_mode",
                        "baseline",
                        "final",
                        "delta_area_pct",
                        "delta_delay_pct",
                        "weighted_gain_pp",
                        "both_smaller",
                        "selection",
                        "turns_used",
                        "tool_calls",
                        "proved_rules",
                        "runtime_s",
                        "prompt_tokens",
                        "completion_tokens",
                        "api_attempts",
                        "status",
                        "winner_label",
                    )
                }
                row["report"] = (directory / "report.json").relative_to(args.out.resolve()).as_posix()
                summary.append(row)
                print(json.dumps(row, ensure_ascii=False))
                continue
            result, directory = run_case(
                rtl,
                args.out / name,
                top=args.top,
                tb=tb,
                backend=args.backend,
                rounds=rounds,
                token_limit=args.token_limit,
                max_depth=args.max_depth,
                candidates=args.candidate,
                model_rounds=args.model_rounds,
                experience_path=args.experience,
                polish_after_model=not args.no_polish,
                use_planner=not args.no_planner,
                beam=args.beam,
                use_mockturtle=not args.no_mockturtle,
            )
            row = {
                k: result[k]
                for k in (
                    "top",
                    "baseline",
                    "final",
                    "selection",
                    "sta_verdict",
                    "demo_verdict",
                    "runtime_s",
                    "prompt_tokens",
                    "completion_tokens",
                    "api_attempts",
                    "model_rounds",
                    "model_status",
                    "experience_error",
                    "meets_depth_limit",
                )
            }
            row["report"] = (directory / "report.json").relative_to(args.out.resolve()).as_posix()
            if not result["meets_depth_limit"] or (
                args.backend == "deepseek"
                and result["model_rounds"]
                and not any(r["source"] == "deepseek" and r["candidate"] for r in result["rounds"])
            ):
                ok = False
        except (RuntimeError, ValueError, OSError) as exc:
            row = {"error": str(exc)}
            ok = False
        summary.append({"case": name, **row})
        print(name, json.dumps(row, ensure_ascii=True), flush=True)
    dest = args.out / f"summary-{uuid4().hex[:12]}.json"
    dest.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    print(dest.resolve())
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
