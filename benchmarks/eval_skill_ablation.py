"""Leak-free A/B/C skill ablation harness on the 6 unseen OOD benchmark families.

Groups:
  A: No experience library (`experience_path=None`)
  B: Fixed manually authored skills (`output/skill_library/manual_fixed_skills.sqlite3`)
  C: Offline-learned Dr. RTL-style Skill Library (`output/skill_library/seed_skills.sqlite3`)

Defaults to `--mode dry-run` (0 LLM API calls). `--mode live` invokes the configured API.
"""

import argparse
import json
from pathlib import Path
import shutil
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.config import BENCHMARKS_DIR, OUTPUT_DIR, llm_config
from src.optimizer.experience import ExperienceStore, fingerprint, structural_features
from src.utils.verilog_helper import interface, top_name
from src.workflow.runner import run_case


OOD_CASES = [
    ("addsubz", "addsubz/addsubz_v3_dual_adder.v", "tb/stim_addsubz.v"),
    ("gcd", "gcd/gcd_v1.v", "tb/stim_gcd.v"),
    ("mac8", "mac8/mac8_v4_seq_shared.v", "tb/stim_mac8.v"),
    ("mult8", "mult8/mult8_v2_shiftadd_ripple.v", "tb/stim_mult8.v"),
    ("mux2to1v", "mux2to1v/mux2to1v_v2_case.v", "tb/stim_mux2to1v.v"),
    ("popcount3", "popcount3/popcount3_v2_case.v", "tb/stim_popcount3.v"),
]


def _estimate_budget(cases, backend, rounds, model_rounds, groups):
    calls_per_case = rounds if backend == "deepseek" else model_rounds
    # Empirical average from Public Cases 1-8 `deepseek-flash` (reasoning_effort="none"):
    # ~1,500 prompt + ~850 completion tokens per call.
    avg_prompt, avg_completion = 1500, 850
    total_calls = len(cases) * calls_per_case * len(groups)
    # Account for ~15% retry overhead for syntax/duplicate errors.
    upper_calls = int(round(total_calls * 1.2))
    return {
        "backend": backend,
        "model": llm_config.model,
        "reasoning_effort": llm_config.reasoning_effort,
        "cases": len(cases),
        "groups": groups,
        "planned_rounds_per_case": calls_per_case,
        "expected_api_calls": total_calls,
        "upper_bound_api_calls_with_retries": upper_calls,
        "estimated_prompt_tokens": upper_calls * avg_prompt,
        "estimated_completion_tokens": upper_calls * avg_completion,
        "estimated_total_tokens": upper_calls * (avg_prompt + avg_completion),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=["dry-run", "live"], default="dry-run")
    parser.add_argument("--backend", choices=["hybrid", "deepseek"], default="deepseek")
    parser.add_argument("--rounds", type=int, default=3)
    parser.add_argument("--model-rounds", type=int, default=1)
    parser.add_argument("--token-limit", type=int, default=16000)
    parser.add_argument("--seed-db", type=Path, default=OUTPUT_DIR / "skill_library" / "seed_skills.sqlite3")
    parser.add_argument("--manual-db", type=Path, default=OUTPUT_DIR / "skill_library" / "manual_fixed_skills.sqlite3")
    parser.add_argument("--out", type=Path, default=OUTPUT_DIR / "ablation_ood")
    parser.add_argument("--run-local-baseline", action="store_true",
                        help="During dry-run, also evaluate the 0-API local baseline on all 6 OOD cases")
    parser.add_argument("--groups", nargs="+", choices=["A", "B", "C"], default=["A", "B", "C"])
    args = parser.parse_args()

    pub = BENCHMARKS_DIR / "public"
    args.out.mkdir(parents=True, exist_ok=True)
    seed_store = ExperienceStore(args.seed_db) if args.seed_db.is_file() else None
    manual_store = ExperienceStore(args.manual_db) if args.manual_db.is_file() else None

    if args.mode == "dry-run":
        preview = []
        for name, rtl_rel, tb_rel in OOD_CASES:
            rtl = pub / rtl_rel
            tb = pub / tb_rel
            src = rtl.read_text(encoding="utf-8-sig")
            top = top_name(src)
            design_id = fingerprint(src)
            tags = sorted(structural_features(src))
            item = {
                "case": name,
                "top": top,
                "ports": len(interface(src, top).ports),
                "tb_ok": tb.is_file() and "__VCD__" in tb.read_text(encoding="utf-8-sig"),
                "tags": tags,
                "group_B_retrieved": list(manual_store.retrieve_bundle(design_id, src, design_family=name)["skills"].values()) if manual_store else [],
                "group_C_retrieved": seed_store.retrieve_bundle(design_id, src, design_family=name) if seed_store else {},
            }
            if args.run_local_baseline:
                res, _ = run_case(rtl, args.out / "local_baseline" / name, top=top, tb=tb, backend="local")
                item["local_baseline"] = {
                    "baseline": res["baseline"],
                    "final": res["final"],
                    "runtime_s": res["runtime_s"],
                }
            preview.append(item)

        report = {
            "mode": "dry-run",
            "api_calls_made": 0,
            "budget_estimate_if_live": _estimate_budget(OOD_CASES, args.backend, args.rounds, args.model_rounds, args.groups),
            "cases": preview,
        }
        dest = args.out / "dry_run_plan.json"
        dest.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
        print(json.dumps(report, indent=2, ensure_ascii=False))
        return 0

    results = {}
    for group in args.groups:
        gdir = args.out / f"group_{group}"
        gdir.mkdir(parents=True, exist_ok=True)
        exp_path = None
        if group == "B":
            exp_path = gdir / "skills.sqlite3"
            shutil.copy2(args.manual_db, exp_path)
        elif group == "C":
            exp_path = gdir / "skills.sqlite3"
            shutil.copy2(args.seed_db, exp_path)

        rows = []
        for name, rtl_rel, tb_rel in OOD_CASES:
            res, _ = run_case(
                pub / rtl_rel, gdir / name,
                tb=pub / tb_rel,
                backend=args.backend,
                rounds=args.rounds,
                model_rounds=args.model_rounds,
                token_limit=args.token_limit,
                experience_path=exp_path,
                polish_after_model=True,
            )
            rows.append({
                "case": name,
                "baseline": res["baseline"],
                "final": res["final"],
                "selection": res["selection"],
                "prompt_tokens": res["prompt_tokens"],
                "completion_tokens": res["completion_tokens"],
                "api_attempts": res["api_attempts"],
                "runtime_s": res["runtime_s"],
                "post_polish_wins": sum(1 for p in res.get("post_polish", []) if p.get("accepted")),
                "verified_rounds": sum(1 for r in res.get("rounds", []) if r.get("verified")),
                "total_rounds": len(res.get("rounds", [])),
                "experience_used_rounds": sum(1 for r in res.get("rounds", []) if r.get("experience_used")),
                "anti_patterns_used_rounds": sum(1 for r in res.get("rounds", []) if r.get("anti_patterns_used")),
                "experience_recorded": [r["experience_recorded"] for r in res.get("rounds", []) if r.get("experience_recorded")],
            })
            print(f"[Group {group}] {name}: {json.dumps(rows[-1], ensure_ascii=True)}", flush=True)
        results[group] = rows
        (args.out / "ablation_results.json").write_text(
            json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8"
        )

    dest = args.out / "ablation_results.json"
    dest.write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
    print(dest)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
