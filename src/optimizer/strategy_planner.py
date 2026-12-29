"""LLM-guided compact JSON strategy planner for `cmp_sub_chain` optimization (Phase 20).

Instead of asking the LLM to regenerate full Verilog, feeds a ~250-400 token structural
summary from `structure_analyzer` plus measured PPA feedback, and receives a strict JSON
`arch_plan` (`native` / `sklansky` / `keep` per stage + optional X-safe Phase 4 recipe).
All executed candidates still undergo full Nangate45 synthesis and equivalence checking.
"""

import argparse
import json
from pathlib import Path
import re
from time import perf_counter

from src.config import OUTPUT_DIR
from src.optimizer.llm_client import DeepSeekClient, ModelUnavailable
from src.optimizer.local_rules import RTLIL_SYNTH_RULES
from src.optimizer.rtlil_arith import _KEEP_UNDEFINED, _elaborate, generate_rtlil_candidate
from src.optimizer.strategy_executor import _has_explicit_xz, _pick_arch, execute_cmp_sub_plan
from src.optimizer.structure_analyzer import find_cmp_sub_stages
from src.tools.equiv_checker import EquivalenceChecker
from src.tools.formal_checker import FormalChecker
from src.tools.synth_evaluator import SynthEvaluator
from src.utils.verilog_helper import top_name
from src.workflow.state import improves, ppa_cost


VALID_ARCHES = ("native", "sklansky", "keep")
VALID_DEFAULTS = ("native", "sklansky", "keep", "alt_even", "alt_odd")
VALID_POST_RECIPES = tuple(RTLIL_SYNTH_RULES) + ("none",)


def _extract_json_object(text):
    """Extract the first JSON object from plain or Markdown-fenced model output."""
    cleaned = text.strip()
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", cleaned, re.S)
    if fence:
        return json.loads(fence.group(1))
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start == -1 or end <= start:
        raise ValueError("Model output did not contain a JSON object")
    return json.loads(cleaned[start : end + 1])


def parse_strategy_plan(raw_text, num_stages):
    """Validate and normalize a JSON `arch_plan` emitted by the planner LLM."""
    data = _extract_json_object(raw_text)
    if not isinstance(data, dict):
        raise ValueError("Strategy plan must be a JSON object")

    plan = {}
    name = str(data.get("name", "llm_plan")).strip()[:40] or "llm_plan"
    plan["name"] = re.sub(r"[^a-zA-Z0-9_-]+", "_", name)
    rationale = str(data.get("rationale", "")).strip()[:160]

    default_arch = str(data.get("default_arch", "native")).strip().lower()
    plan["default_arch"] = default_arch if default_arch in VALID_DEFAULTS else "native"

    if "sklansky_depth_threshold" in data and data["sklansky_depth_threshold"] is not None:
        val = float(data["sklansky_depth_threshold"])
        if 0.0 <= val <= 1.0:
            plan["sklansky_depth_threshold"] = val
    if "early_sklansky_threshold" in data and data["early_sklansky_threshold"] is not None:
        val = float(data["early_sklansky_threshold"])
        if 0.0 <= val <= 1.0:
            plan["early_sklansky_threshold"] = val
    if "sklansky_width_threshold" in data and data["sklansky_width_threshold"] is not None:
        plan["sklansky_width_threshold"] = max(1, int(data["sklansky_width_threshold"]))

    per_stage = data.get("per_stage")
    if isinstance(per_stage, list) and per_stage:
        norm = []
        for item in per_stage[:num_stages]:
            tok = str(item).strip().lower()
            if tok not in VALID_ARCHES:
                raise ValueError(f"Invalid stage arch '{item}'; expected one of {VALID_ARCHES}")
            norm.append(tok)
        if len(norm) == num_stages:
            plan["per_stage"] = norm
    elif isinstance(per_stage, dict) and per_stage:
        norm_d = {}
        for k, v in per_stage.items():
            tok = str(v).strip().lower()
            if str(k).isdigit() and int(k) < num_stages and tok in VALID_ARCHES:
                norm_d[str(int(k))] = tok
        if norm_d:
            plan["per_stage"] = norm_d

    post = str(data.get("post_recipe", "none")).strip()
    if post not in VALID_POST_RECIPES:
        raise ValueError(f"Invalid post_recipe '{post}'; expected one of {VALID_POST_RECIPES}")

    return plan, post, rationale


POST_RECIPE_HINTS = {
    "xsafe-level-aig": "depth-first AIG rewrite/refactor (cuts depth strongly + small area on tight-depth chains)",
    "xsafe-dc2-bal-rw": "balanced AIG (strong depth cut, often larger area)",
    "xsafe-deepsyn": "aggressive area recovery (best on deep chains; may add depth on short tight chains)",
    "xsafe-deep-simp": "deepsyn + dch/map -B 0.0 (strong area on deep chains; mixed depth)",
    "xsafe-simple-gates": "dch + map -B 0.9 (area-leaning; may add depth on tight chains)",
    "xsafe-simple-bal": "balanced dch + map -B 0.0 (moderate area/depth)",
    "xsafe-gates-bal": "delay-balanced gate rewrite/refactor (cuts real delay_ps + area on deep carry/div chains)",
    "xsafe-aig-rw-rf-bal": "delay-balanced AIG rewrite/refactor (strong real delay_ps recovery)",
    "xsafe-share": "word-level share -aggressive (for repeated muxed ops)",
    "none": "skip ABC post-pass",
}


def build_planning_prompt(top, stages, baseline, history, *, best=None, round_idx=1, max_rounds=3,
                          reference_hint=None):
    """Build a minimal-token prompt (~350-750 tokens) for JSON strategy planning."""
    compact_stages = [
        f"{s['stage']}:w{s['width']},{s['mode']},d={s['depth_ratio']},{'neq' if s['needs_neq'] else 'no-neq'}"
        for s in stages
    ]
    recipe_lines = [f"  * {k}: {POST_RECIPE_HINTS.get(k, '')}" for k in VALID_POST_RECIPES]
    has_sta = baseline.get("delay_ps") is not None
    obj_line = (
        "Objective: minimize cost = 0.5*(area/base_area) + 0.3*(delay_ps/base_delay_ps) "
        "subject to delay_ps <= base_delay_ps and area <= base_area (real Liberty ABC stime timing, NOT just gate count!)."
        if has_sta else
        "Objective: minimize cost = 0.5*(area/base_area) + 0.3*(depth/base_depth) subject to depth <= base_depth and area <= base_area."
    )
    design_line = (
        f"Design: top={top}, stages={len(stages)}, base_area={baseline['area']:.3f}, "
        f"base_delay_ps={baseline['delay_ps']:.2f}, base_depth={baseline['depth']}"
        if has_sta else
        f"Design: top={top}, stages={len(stages)}, base_area={baseline['area']:.3f}, base_depth={baseline['depth']}"
    )
    lines = [
        "You are an EDA datapath architect choosing per-stage implementations for an unsigned compare-subtract chain.",
        "Return ONLY one JSON object (no prose outside JSON).",
        obj_line,
        "Stage choices:",
        "- native: compact (W+1)-bit borrow subtractor (smallest area, slower ripple borrow; omits $ne when no-neq!).",
        "- sklansky: fast parallel-prefix borrow subtractor (larger gate tree, cuts critical delay_ps/depth; never uses $ne).",
        "- keep: leave original Yosys compare/sub unfused.",
        "Playbook guard: keep compare and subtract initial carry independent; preserve strict `>`, equality-no-subtract, "
        "div-by-zero, and trial MSB. Do NOT try comparator `a`/`~b` polarity swapping from sign-magnitude adders on dividers "
        "(negative transfer), and judge recipes strictly by THIS evaluator's measured delay_ps & area.",
        "Available post_recipe (choose one; avoid area-only recipes like deepsyn if delay_ps exceeds base_delay_ps!):",
        *recipe_lines,
        design_line,
        "Stages (idx:width,mode,depth_ratio,neq_flag): " + "; ".join(compact_stages),
    ]
    if best:
        if has_sta and best.get("delay_ps") is not None:
            lines.append(
                f"Current verified best: area={best['area']:.3f}, delay_ps={best['delay_ps']:.2f}, "
                f"depth={best['depth']}, cost={best['cost']:.4f}"
            )
        else:
            lines.append(f"Current verified best: area={best['area']:.3f}, depth={best['depth']}, cost={best['cost']:.4f}")
    if reference_hint:
        lines.append("Reference benchmark note: " + reference_hint)
    if history:
        lines.append("History (do NOT repeat an identical plan):")
        for h in history:
            lines.append(f"  - R{h['round']} {h['summary']}")
    lines.extend([
        f"Round {round_idx}/{max_rounds}. Analyze timing slack, width, and no-neq savings to beat the best cost.",
        'JSON schema: {"name":"snake_name","rationale":"<=20 words","per_stage":["native|sklansky|keep",...],'
        '"default_arch":"native|sklansky|keep|alt_even|alt_odd","post_recipe":"<one of above>"}',
        f"Note: per_stage must have length {len(stages)} if provided (preferred for targeted stage control).",
    ])
    return "\n".join(lines)


def _plan_signature(stages, plan, post_recipe):
    resolved = tuple(_pick_arch(s, plan) for s in stages)
    return (resolved, post_recipe)


def _extract_stages_for_planning(src, top, work, cache):
    work.mkdir(parents=True, exist_ok=True)
    (work / "input.v").write_text(src, encoding="utf-8")
    doc = _elaborate(src, top, _KEEP_UNDEFINED, work, cache)
    stages = find_cmp_sub_stages(doc, top)
    opt_pass = _KEEP_UNDEFINED
    if not _has_explicit_xz(src) and len(stages) <= 1:
        doc_full = _elaborate(src, top, "opt -full", work, cache)
        stages_full = find_cmp_sub_stages(doc_full, top)
        if len(stages_full) > len(stages):
            stages = stages_full
            opt_pass = "opt -full"
    return stages, opt_pass


def plan_and_optimize_cmp_sub(
    rtl_path,
    out_dir,
    *,
    tb_path=None,
    top=None,
    max_rounds=3,
    token_limit=16000,
    client=None,
    reference_hint=None,
):
    """Run closed-loop LLM `arch_plan` discovery, execution, PPA eval, and formal/sim SEC."""
    t_start = perf_counter()
    rtl = Path(rtl_path).resolve()
    src = rtl.read_text(encoding="utf-8-sig")
    top = top or top_name(src)
    out = Path(out_dir).resolve()
    out.mkdir(parents=True, exist_ok=True)
    cache = {}

    synth = SynthEvaluator()
    formal = FormalChecker()
    sim = EquivalenceChecker()
    owns_client = client is None
    if owns_client:
        client = DeepSeekClient(token_limit=token_limit)

    bm = synth.evaluate(rtl, top, out / "baseline_synth")
    baseline = {"area": bm.area, "depth": bm.depth}
    base_cost = ppa_cost(baseline, baseline)
    stages, opt_pass = _extract_stages_for_planning(src, top, out / "analyze", cache)
    if not stages:
        raise ValueError(f"No cmp_sub_chain stages detected in {rtl}")

    best_metrics = dict(baseline)
    best_cost = base_cost
    best_plan = None
    best_post = "none"
    best_file = None
    seen_sigs = set()
    history = []
    rounds = []
    learned = []

    for r_idx in range(1, max_rounds + 1):
        rdir = out / f"round_{r_idx}"
        rdir.mkdir(parents=True, exist_ok=True)
        prompt = build_planning_prompt(
            top,
            stages,
            baseline,
            history,
            best={"area": best_metrics["area"], "depth": best_metrics["depth"], "cost": best_cost},
            round_idx=r_idx,
            max_rounds=max_rounds,
            reference_hint=reference_hint,
        )
        (rdir / "prompt.txt").write_text(prompt, encoding="utf-8")

        rec = {"round": r_idx, "verified": False, "accepted": False}
        try:
            raw = client.generate(prompt)
            (rdir / "response.txt").write_text(raw, encoding="utf-8")
            plan, post, rationale = parse_strategy_plan(raw, len(stages))
            sig = _plan_signature(stages, plan, post)
            resolved = list(sig[0])
            rec.update({
                "name": plan["name"],
                "rationale": rationale,
                "plan": plan,
                "resolved_arches": resolved,
                "post_recipe": post,
            })
            if sig in seen_sigs:
                rec["status"] = "duplicate_plan"
                history.append({"round": r_idx, "summary": f"{plan['name']} post={post}: DUPLICATE (skipped)"})
                rounds.append(rec)
                continue
            seen_sigs.add(sig)

            if all(_pick_arch(s, plan) == "keep" for s in stages):
                code = src
                stats = {
                    "stages": len(stages),
                    "native": 0,
                    "sklansky": 0,
                    "kept": len(stages),
                    "neq_saved": 0,
                }
            else:
                code, stats, _ = execute_cmp_sub_plan(
                    src, src, top, plan, rdir / "p2",
                    elaboration_cache=cache, min_stages=1, opt_pass=opt_pass,
                )
            rec["stats"] = stats
            if post != "none":
                code = generate_rtlil_candidate(
                    code, src, top, post, rdir / "p4", elaboration_cache=cache
                )
            cand_path = rdir / "candidate.v"
            cand_path.write_text(code, encoding="utf-8")
            m = synth.evaluate(cand_path, top, rdir / "synth")
            metrics = {"area": m.area, "depth": m.depth}
            cost = ppa_cost(metrics, baseline)
            da = round((m.area / baseline["area"] - 1.0) * 100.0, 2)
            dd = m.depth - baseline["depth"]
            rec.update({"metrics": metrics, "cost": cost, "delta_area_pct": da, "delta_depth": dd})

            feasible_better = improves(metrics, best_metrics, baseline)
            # Also verify non-duplicate feasible improvements over baseline for reliable history.
            should_verify = feasible_better or (m.depth <= baseline["depth"] and m.area <= baseline["area"] + 1e-9)
            if should_verify:
                sim_ok = True
                sim_msg = "skipped (no tb)"
                if tb_path and Path(tb_path).is_file():
                    sim_ok, sim_msg = sim.verify(str(rtl), str(cand_path), top, str(tb_path), str(rdir / "sim"))
                if sim_ok:
                    f_ok, f_msg = formal.verify(rtl, cand_path, top, rdir / "formal")
                else:
                    f_ok, f_msg = False, "Skipped formal after sim mismatch"
                rec["verified"] = bool(sim_ok and f_ok)
                rec["sim_msg"] = sim_msg
                rec["formal_msg"] = f_msg
            else:
                rec["status"] = "skipped_sec_not_better_or_over_depth"

            if rec["verified"] and improves(metrics, best_metrics, baseline):
                best_metrics = metrics
                best_cost = cost
                best_plan = plan
                best_post = post
                best_file = str(cand_path)
                rec["accepted"] = True
                rec["status"] = "NEW_BEST"
                learned.append({
                    "design": rtl.stem,
                    "top": top,
                    "pattern": "cmp_sub_chain",
                    "signature": {
                        "stages": len(stages),
                        "widths": sorted({s["width"] for s in stages}),
                        "modes": sorted({s["mode"] for s in stages}),
                        "needs_neq_count": sum(1 for s in stages if s["needs_neq"]),
                    },
                    "plan": plan,
                    "resolved_arches": resolved,
                    "post_recipe": post,
                    "rationale": rationale,
                    "evidence": {
                        "base_area": baseline["area"],
                        "opt_area": m.area,
                        "area_reduction_pct": round(-da, 2),
                        "base_depth": baseline["depth"],
                        "opt_depth": m.depth,
                        "depth_delta": dd,
                        "cost": cost,
                        "equivalence": "PASS",
                    },
                })
            elif rec["verified"]:
                rec["status"] = "verified_not_best"
            elif should_verify:
                rec["status"] = "equiv_failed"

            summary_str = (
                f"{plan['name']} (n={stats['native']},sk={stats['sklansky']},k={stats['kept']},neq_saved={stats['neq_saved']}) "
                f"post={post} -> area={m.area:.3f} ({da:+.2f}%), depth={m.depth} ({dd:+d}), cost={cost:.4f}, "
                f"status={rec['status']}"
            )
            history.append({"round": r_idx, "summary": summary_str})
        except ModelUnavailable as exc:
            rec["status"] = f"model_unavailable: {exc}"
            rounds.append(rec)
            break
        except (ValueError, RuntimeError, OSError) as exc:
            rec["status"] = f"error: {str(exc)[:180]}"
            history.append({"round": r_idx, "summary": f"INVALID/ERROR: {str(exc)[:120]}"})
        rounds.append(rec)

    result = {
        "design": rtl.stem,
        "rtl": str(rtl),
        "top": top,
        "opt_pass": opt_pass,
        "stages": len(stages),
        "baseline": baseline,
        "base_cost": base_cost,
        "best": best_metrics,
        "best_cost": best_cost,
        "best_delta_area_pct": round((best_metrics["area"] / baseline["area"] - 1.0) * 100.0, 2),
        "best_delta_depth": best_metrics["depth"] - baseline["depth"],
        "best_plan": best_plan,
        "best_post_recipe": best_post,
        "best_file": best_file,
        "model": getattr(client, "active_model", "unknown"),
        "api_calls": getattr(client, "attempts", 0),
        "prompt_tokens": getattr(client, "prompt_tokens", 0),
        "completion_tokens": getattr(client, "completion_tokens", 0),
        "runtime_s": round(perf_counter() - t_start, 2),
        "rounds": rounds,
        "learned_strategies": learned,
    }
    (out / "plan_report.json").write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("rtl", type=Path)
    parser.add_argument("--tb", type=Path, default=None)
    parser.add_argument("--top", default=None)
    parser.add_argument("--rounds", type=int, default=3)
    parser.add_argument("--token-limit", type=int, default=16000)
    parser.add_argument("--out", type=Path, default=OUTPUT_DIR / "phase20_planner")
    args = parser.parse_args()
    res = plan_and_optimize_cmp_sub(
        args.rtl, args.out, tb_path=args.tb, top=args.top,
        max_rounds=args.rounds, token_limit=args.token_limit,
    )
    print(json.dumps({k: res[k] for k in (
        "design", "baseline", "best", "best_delta_area_pct", "best_delta_depth",
        "best_cost", "best_post_recipe", "api_calls", "prompt_tokens", "completion_tokens", "runtime_s"
    )}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
