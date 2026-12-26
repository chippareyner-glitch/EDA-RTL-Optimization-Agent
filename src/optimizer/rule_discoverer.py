"""Closed-loop LLM rule discovery for Lean ASPEN (propose -> Yosys SAT -> repair -> Nangate45 PPA)."""

import argparse
import json
from pathlib import Path
import re
from time import perf_counter

from src.config import BENCHMARKS_DIR, OUTPUT_DIR, WORKSPACE_ROOT, llm_config
from src.optimizer.llm_client import DeepSeekClient
from src.optimizer.rule_dsl import RuleSpec, apply_rule_to_verilog, expr_to_verilog, validate_rule_spec
from src.optimizer.rule_engine import SEED_CANDIDATE_RULES
from src.optimizer.rule_verifier import RuleStore, export_rule_catalog, screen_rule_ppa, verify_rule_formal


KNOWN_SEED_NAMES = {r.name for r in SEED_CANDIDATE_RULES if not r.name.startswith("trap_")}
KNOWN_SEED_PAIRS = {
    (json.dumps(r.lhs, sort_keys=True), json.dumps(r.rhs, sort_keys=True))
    for r in SEED_CANDIDATE_RULES
}


def _extract_json_array(text):
    fenced = re.search(r"```(?:json)?\s*(\[.*?\])\s*```", text, re.S | re.I)
    raw = fenced.group(1) if fenced else None
    if raw is None:
        start, end = text.find("["), text.rfind("]")
        if start == -1 or end <= start:
            raise ValueError("Model response did not contain a JSON array")
        raw = text[start : end + 1]
    data = json.loads(raw)
    if not isinstance(data, list):
        raise ValueError("Parsed JSON root is not a list")
    return data


def _build_proposal_prompt(known_desc, count=12, feedback_items=None):
    base = (
        "You are an RTL datapath rewrite-rule discovery engine (ASPEN-style). "
        f"Propose {count} NOVEL fixed-width bitvector rewrite rules as a single JSON array ONLY (no prose).\n"
        "Each item MUST have keys:\n"
        '  {"name": "snake_case_id", "lhs": <AST>, "rhs": <AST>, '
        '"signed_modes": [false, true], "conditions": "short rule note"}\n'
        "AST grammar (NO other keys allowed):\n"
        '- Variable: {"var": "A"}  (uppercase A-Z, digits, underscore)\n'
        '- Constant: {"const": 0}  (integer 0..65535)\n'
        '- Unary ops: {"op": "not"|"neg", "args": [x]}\n'
        '- Binary ops: {"op": "add"|"sub"|"mul"|"and"|"or"|"xor"|"shl"|"shr", "args": [a, b]}\n'
        '- Ternary op: {"op": "mux", "args": [s, t, f]}\n'
        "Constraints: max depth 6, max 24 nodes, every var in rhs must appear in lhs, "
        "exact modular 2^W equivalence for every width in [4, 8, 16] (signed and unsigned when signed_modes includes true). "
        "Prefer rules that actually reduce Nangate45 gate area and/or logic depth (e.g., strength reduction for mul by 3/5/6/7/9/10, "
        "shared add/sub/xor/shift across muxes, arithmetic/bitwise factoring, carry/borrow or De Morgan/consensus simplifications, "
        "subtract-to-add-not identities, avoiding rules ABC already absorbs trivially).\n"
        "Do NOT duplicate these existing seed rules:\n"
        + "\n".join(f"- {line}" for line in known_desc)
    )
    if feedback_items:
        base += (
            "\n\nPrevious round feedback (REPAIR rejected/invalid rules where possible, and add fresh PPA-positive rules):\n"
            + json.dumps(feedback_items, ensure_ascii=False)
        )
    return base


def _parse_rules(items, seen_pairs):
    parsed = []
    errors = []
    for idx, item in enumerate(items):
        if not isinstance(item, dict):
            errors.append({"index": idx, "error": "Entry is not a JSON object"})
            continue
        name = str(item.get("name", f"llm_rule_{idx}")).strip().lower()
        name = re.sub(r"[^a-z0-9_\-]", "_", name)[:48]
        if not name or not name[0].isalpha():
            name = f"llm_rule_{idx}"
        try:
            sm = item.get("signed_modes", [False, True])
            if not isinstance(sm, list) or not sm:
                sm = [False]
            spec = RuleSpec(
                name=name,
                lhs=item["lhs"],
                rhs=item["rhs"],
                signed_modes=tuple(bool(x) for x in sm),
                conditions=str(item.get("conditions", ""))[:180],
                source="llm",
            )
            validate_rule_spec(spec)
            key = (json.dumps(spec.lhs, sort_keys=True), json.dumps(spec.rhs, sort_keys=True))
            if key in seen_pairs:
                errors.append({"name": name, "error": "Duplicate of an already known rule"})
                continue
            seen_pairs.add(key)
            parsed.append(spec)
        except (KeyError, ValueError, TypeError) as exc:
            errors.append({"name": name, "raw": item, "error": str(exc)})
    return parsed, errors


def _scan_real_benchmarks(verified_rules):
    files = []
    pub_demo = WORKSPACE_ROOT / "opti_demo_repo" / "opti_demo-main" / "case"
    for i in range(1, 9):
        p = pub_demo / f"case{i}" / "rtl.v"
        if p.is_file():
            files.append((f"case{i}", p))
    for p in sorted((BENCHMARKS_DIR / "public").rglob("*.v")):
        if "tb" not in p.parts:
            files.append((p.stem, p))
    hits = []
    for rule in verified_rules:
        matched = []
        for label, fp in files:
            src = fp.read_text(encoding="utf-8-sig")
            _, changed = apply_rule_to_verilog(src, rule)
            if changed:
                matched.append(label)
        if matched:
            hits.append({"rule": rule.name, "matched_designs": matched})
    return hits


def run_discovery(rounds=2, count_per_round=12, out_dir=None, token_limit=24000, fresh=False):
    t0 = perf_counter()
    out_dir = Path(out_dir or OUTPUT_DIR / "rule_library_llm")
    out_dir.mkdir(parents=True, exist_ok=True)
    db_path = out_dir / "llm_rules.sqlite3"
    if fresh and db_path.exists():
        db_path.unlink()
    store = RuleStore(db_path)

    known_desc = [
        f"{r.name}: {expr_to_verilog(r.lhs)} -> {expr_to_verilog(r.rhs)}"
        for r in SEED_CANDIDATE_RULES if not r.name.startswith("trap_")
    ]
    seen_pairs = set(KNOWN_SEED_PAIRS)
    for existing_rule, existing_status in store.load_all_rules():
        seen_pairs.add((json.dumps(existing_rule.lhs, sort_keys=True), json.dumps(existing_rule.rhs, sort_keys=True)))
        if existing_status == "verified":
            known_desc.append(f"{existing_rule.name}: {expr_to_verilog(existing_rule.lhs)} -> {expr_to_verilog(existing_rule.rhs)}")
    client = DeepSeekClient(config=llm_config, token_limit=token_limit)

    round_logs = []
    feedback_items = None
    for r_idx in range(1, rounds + 1):
        target_cnt = count_per_round if r_idx == 1 else max(8, len(feedback_items or []))
        prompt = _build_proposal_prompt(known_desc, count=target_cnt, feedback_items=feedback_items)
        raw_reply = client.generate(prompt)
        (out_dir / f"round_{r_idx}_reply.txt").write_text(raw_reply, encoding="utf-8")
        try:
            items = _extract_json_array(raw_reply)
        except (ValueError, json.JSONDecodeError) as exc:
            round_logs.append({"round": r_idx, "parse_error": str(exc)})
            feedback_items = [{"error": f"Return valid JSON array only: {exc}"}]
            continue

        specs, parse_errors = _parse_rules(items, seen_pairs)
        verified_out = []
        next_feedback = list(parse_errors)
        for spec in specs:
            status, reason, matrix = verify_rule_formal(spec)
            ppa = screen_rule_ppa(spec, width=8, signed=False) if status == "verified" else None
            rid = store.upsert(spec, status, reason, matrix, ppa)
            entry = {
                "id": rid,
                "name": spec.name,
                "rewrite": f"{expr_to_verilog(spec.lhs)} -> {expr_to_verilog(spec.rhs)}",
                "formal_status": status,
                "reason": reason,
                "ppa": ppa,
            }
            verified_out.append(entry)
            if status == "verified":
                known_desc.append(f"{spec.name}: {entry['rewrite']}")
                if ppa and not ppa["ppa_gain"] and ppa["area_delta_pct"] > 0:
                    next_feedback.append({
                        "name": spec.name, "status": "verified_but_ppa_negative",
                        "area_delta_pct": ppa["area_delta_pct"],
                        "depth_delta": ppa["depth_delta"],
                        "note": "Avoid PPA-negative direction; try stronger factoring or strength reduction.",
                    })
            else:
                next_feedback.append({
                    "name": spec.name, "status": status, "reason": reason,
                    "lhs": spec.lhs, "rhs": spec.rhs,
                    "note": "Fix the counterexample or narrow signed_modes if only unsigned holds.",
                })
        round_logs.append({
            "round": r_idx,
            "proposed_count": len(items),
            "parse_errors": len(parse_errors),
            "results": verified_out,
        })
        feedback_items = next_feedback[:10]

    catalog_path = out_dir / "llm_rules_catalog.md"
    export_rule_catalog(store, catalog_path)
    pos_rules = store.load_verified_rules(require_ppa_gain=True)
    bench_hits = _scan_real_benchmarks(pos_rules)

    report = {
        "model": client.active_model,
        "reasoning_effort": llm_config.reasoning_effort,
        "rounds": rounds,
        "api_attempts": client.attempts,
        "prompt_tokens": client.prompt_tokens,
        "completion_tokens": client.completion_tokens,
        "total_tokens": client.prompt_tokens + client.completion_tokens,
        "runtime_s": round(perf_counter() - t0, 2),
        "summary": store.summary(),
        "rule_db": str(db_path),
        "catalog": str(catalog_path),
        "benchmark_hits": bench_hits,
        "round_logs": round_logs,
    }
    report_path = out_dir / "discovery_report.json"
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rounds", type=int, default=2)
    parser.add_argument("--count", type=int, default=12)
    parser.add_argument("--token-limit", type=int, default=24000)
    parser.add_argument("--out", type=Path, default=OUTPUT_DIR / "rule_library_llm")
    parser.add_argument("--fresh", action="store_true", help="Delete existing llm_rules.sqlite3 before discovery")
    args = parser.parse_args()
    rep = run_discovery(
        rounds=args.rounds, count_per_round=args.count, out_dir=args.out,
        token_limit=args.token_limit, fresh=args.fresh,
    )
    print(json.dumps(rep, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
