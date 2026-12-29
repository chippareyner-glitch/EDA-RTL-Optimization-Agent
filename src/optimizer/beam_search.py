"""Parallel Multi-Seed Pareto Beam Search over ABC & EPFL mockturtle operators.

Avoids greedy single-chain overwrite by retaining diverse source/arithmetic seeds (baseline +
Phase 1 rewrites + Phase 2/3 arithmetic topologies) and exploring a compact, complementary
portfolio of 2-state-isolated structural operators (Berkeley ABC + optional EPFL `mockturtle`
via `aigverse`) across CPU workers. All final selections undergo full formal + simulation
equivalence checking in `ppa_cost` order before acceptance.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess

from src.optimizer import mockturtle_opt
from src.optimizer.rtlil_arith import ABC_DEEPSYN_RC, XSAFE_RECIPES, generate_rtlil_candidate
from src.utils.verilog_helper import interface, uncomment
from src.workflow.state import improves, is_strict_feasible, ppa_cost


# Curated, high-yield complementary Layer 1/2 operators pruned from Phase 27 hit-rate profiling.
# Dropped zero-win/redundant ops: deepsyn, deepsyn-3, dch-b0, drwsat, syn3-bal, syn4-bal.
BEAM_L1_ABC_OPS = (
    "xsafe-sopb-dch",
    "xsafe-sopb",
    "xsafe-simple-bal",
    "xsafe-simple-gates",
    "xsafe-aig-rw-rf-bal",
    "xsafe-mfs2-dc2-dch9",
    "xsafe-mfs2-dch0",
    "xsafe-gates-bal",
    "xsafe-syn2-a",
)

BEAM_L2_ABC_OPS = (
    "xsafe-sopb-dch",
    "xsafe-simple-bal",
    "xsafe-simple-gates",
    "xsafe-dch-b0",
    "xsafe-mfs2-dc2-dch9",
    "xsafe-mfs2-dch0",
    "xsafe-level-aig",
    "xsafe-gates-bal",
)

BEAM_LARGE_L1_ABC_OPS = (
    "xsafe-sopb-dch",
    "xsafe-simple-bal",
    "xsafe-simple-gates",
    "xsafe-aig-rw-rf-bal",
    "xsafe-mfs2-dch0",
    "xsafe-syn2-a",
)

BEAM_LARGE_L2_ABC_OPS = (
    "xsafe-sopb-dch",
    "xsafe-simple-bal",
    "xsafe-simple-gates",
    "xsafe-mfs2-dch0",
)

BEAM_MT_OPS = (
    ("mt-rw-dc", "xsafe-mfs2-dc2-dch9"),
    ("mt-sop-bal", "xsafe-sopb-dch"),
    ("mt-sop-bal", None),
)

BEAM_MT_OPS_COMPACT = (
    ("mt-sop-bal", "xsafe-sopb-dch"),
    ("mt-sop-bal", None),
)


def estimate_design_cells(baseline: dict, seeds: list[dict] | None = None) -> int:
    """Estimate mapped cell count from baseline metadata or Nangate45 area (~1.15 um^2/cell)."""
    cells = baseline.get("cells")
    if isinstance(cells, (int, float)) and cells > 0:
        return int(cells)
    area = float(baseline.get("area") or 0.0)
    if area > 0:
        return max(1, int(round(area / 1.15)))
    if seeds:
        return max(1, len(str(seeds[0].get("elab", "")).splitlines()))
    return 0


def choose_beam_budget(cell_count: int, requested_width: int | None = None) -> dict:
    """Return circuit-size adaptive beam width, seed cap, operator portfolio, and timeout."""
    if cell_count > 1100:
        base_w = 2
        return {
            "tier": "large",
            "beam_width": min(requested_width, base_w) if requested_width is not None else base_w,
            "max_l1_seeds": 3,
            "l1_ops": BEAM_LARGE_L1_ABC_OPS,
            "l2_ops": BEAM_LARGE_L2_ABC_OPS,
            "mt_ops": BEAM_MT_OPS_COMPACT,
            "op_timeout": 15.0,
        }
    if cell_count >= 200:
        base_w = 3
        return {
            "tier": "medium",
            "beam_width": min(requested_width, base_w) if requested_width is not None else base_w,
            "max_l1_seeds": 4,
            "l1_ops": BEAM_L1_ABC_OPS,
            "l2_ops": BEAM_L2_ABC_OPS,
            "mt_ops": BEAM_MT_OPS,
            "op_timeout": 18.0,
        }
    base_w = 3
    return {
        "tier": "small",
        "beam_width": min(requested_width, base_w) if requested_width is not None else base_w,
        "max_l1_seeds": 6,
        "l1_ops": BEAM_L1_ABC_OPS,
        "l2_ops": BEAM_L2_ABC_OPS,
        "mt_ops": BEAM_MT_OPS,
        "op_timeout": 20.0,
    }


def _select_l1_seeds(seeds: list[dict], max_seeds: int) -> list[dict]:
    if len(seeds) <= max_seeds:
        return [{"label": s["label"], "elab": s["elab"]} for s in seeds]
    # Keep incumbent first when present, then preserve seed diversity order.
    incumbent = [s for s in seeds if s["label"] == "incumbent"]
    rest = [s for s in seeds if s["label"] != "incumbent"]
    ordered = incumbent + rest
    return [{"label": s["label"], "elab": s["elab"]} for s in ordered[:max_seeds]]


def _struct_digest(text: str) -> bytes:
    return hashlib.sha256(re.sub(r"\s+", " ", uncomment(text)).strip().encode()).digest()


def _extract_elab(wrapped_code: str, top: str) -> str | None:
    mapped = f"{top}__mapped"
    m = re.search(rf"\bmodule\s+{re.escape(mapped)}\b.*?\bendmodule\b", wrapped_code, re.S)
    if m:
        return re.sub(rf"(\bmodule\s+){re.escape(mapped)}\b", rf"\g<1>{top}", m.group(), count=1) + "\n"
    single = re.search(rf"\bmodule\s+{re.escape(top)}\b.*?\bendmodule\b", wrapped_code, re.S)
    if single and "eda_gold_" not in single.group() and "eda_opt_" not in single.group():
        if "__eda_opt" in single.group() and "__eda_gold" in single.group():
            return wrapped_code
        return single.group() + "\n"
    return None


_EXPLICIT_XZ_SEQ_RE = re.compile(r"\b\d*'[bBhHoOdD][0-9a-fA-F_]*[xXzZ?]", re.I)
_SEQ_CLOCK_RE = re.compile(r"\balways(?:_ff)?\s*@\s*\([^)]*\b(?:posedge|negedge)\b", re.I)


def _is_xz_sequential(source: str) -> bool:
    code = uncomment(source)
    return bool(_SEQ_CLOCK_RE.search(code) and _EXPLICIT_XZ_SEQ_RE.search(code))


def _chain_uses_mt(chain: str) -> bool:
    return any(tok.startswith("mt-") for tok in chain.split("->")[1:])


def _mt_family_key(chain: str) -> tuple[str, str] | None:
    parts = chain.split("->")
    for idx, tok in enumerate(parts[1:], 1):
        if tok.startswith("mt-"):
            mt_base = tok.split("+", 1)[0]
            return ("->".join(parts[:idx]), mt_base)
    return None


def select_pareto_beam(items: list[dict], baseline: dict, *, k: int = 4, selection_mode: str = "strict") -> list[dict]:
    """Select diverse Pareto frontier elites: best cost, lowest area, fastest delay."""
    if not items or k <= 0:
        return []
    base_a = float(baseline["area"])
    base_d = float(baseline.get("delay_ps") if baseline.get("delay_ps") is not None else baseline["depth"])

    def _dval(m):
        return float(m.get("delay_ps") if m.get("delay_ps") is not None else m["depth"])

    if selection_mode == "weighted":
        pool = list(items)
    else:
        feas = [x for x in items if x["metrics"]["area"] <= base_a and _dval(x["metrics"]) <= base_d]
        pool = feas if feas else items
    picks, seen = [], set()

    def _add(x):
        if x["digest"] not in seen and len(picks) < k:
            seen.add(x["digest"])
            picks.append(x)

    # Keep one anchor from each Pareto corner (cost, area, delay) before adding runners-up
    # so `k=3` never starves the fastest-delay elite out of Layer 2 area recovery.
    for x in sorted(pool, key=lambda it: ppa_cost(it["metrics"], baseline))[:1]:
        _add(x)
    area_pool = [x for x in items if _dval(x["metrics"]) <= base_d * 1.08] or pool
    for x in sorted(area_pool, key=lambda it: (it["metrics"]["area"], _dval(it["metrics"])))[:1]:
        _add(x)
    delay_pool = [x for x in items if x["metrics"]["area"] <= base_a * 1.08] or pool
    for x in sorted(delay_pool, key=lambda it: (_dval(it["metrics"]), it["metrics"]["area"]))[:1]:
        _add(x)
    for x in sorted(pool, key=lambda it: ppa_cost(it["metrics"], baseline)):
        _add(x)
    for x in sorted(items, key=lambda it: ppa_cost(it["metrics"], baseline)):
        _add(x)
    return picks


def _pick_cross_flow(candidates, baseline, evaluate, work, limit, log):
    """Rank proven ABC winners, retaining the best if secondary timing is unavailable."""
    ordered = sorted(candidates, key=lambda c: ppa_cost(c["metrics"], baseline))
    best = ordered[0]
    # Reserve a slot for the best proven pre-beam architecture: a cheaper gate
    # rewrite may have lost optimizations available to the second mapper.
    prior = next((c for c in ordered if "seed" in c), None)
    if prior is not None and limit >= 2 and prior not in ordered[:limit]:
        ordered.remove(prior)
        ordered.insert(limit - 1, prior)
    errors = (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired)
    try:
        ref = evaluate(None, work / "base")
    except errors as exc:
        log["error"] = str(exc)[:240]
        return best
    if not ref:
        log["error"] = "No secondary baseline"
        return best
    log.update(baseline=ref, checked=[], joint=False)
    seen = set()
    for c in ordered:
        if len(seen) >= max(1, limit):
            break
        if c["path"] in seen:
            continue
        seen.add(c["path"])
        rec = {"candidate": c["path"].relative_to(work.parent.parent).as_posix()}
        log["checked"].append(rec)
        try:
            m = evaluate(c["path"], work / f"option_{len(seen)}")
        except errors as exc:
            rec["error"] = str(exc)[:240]
            continue
        rec["metrics"] = m
        # Native STA's depth field is in ps, never compare it to a gate-count limit.
        if m and is_strict_feasible(m, ref):
            log.update(joint=True, selected=rec["candidate"])
            return c
    return best


def run_pareto_beam(
    seeds: list[dict],
    original_source: str,
    top: str,
    spec,
    baseline: dict,
    incumbent_best: dict,
    run_dir: Path,
    *,
    measure_fn,
    sec_fn,
    max_depth=None,
    workers: int | None = None,
    beam_width: int | None = None,
    max_verify: int = 24,
    seen_digests: set | None = None,
    seen_struct: set | None = None,
    use_mockturtle: bool = True,
    selection_mode: str = "strict",
    strict_incumbent: dict | None = None,
    secondary_eval_fn=None,
    secondary_top_k: int = 3,
    verified_seeds=(),
    secondary_log=None,
) -> tuple[dict | None, list[dict]]:
    """Run 2-layer parallel Pareto Beam Search; return `(verified_winner_or_None, log_records)`."""
    if not seeds:
        return None, []
    budget = choose_beam_budget(estimate_design_cells(baseline, seeds), requested_width=beam_width)
    eff_width = budget["beam_width"]
    op_timeout = budget["op_timeout"]
    n_workers = workers if workers is not None else max(1, min(8, os.cpu_count() or 1))
    beam_root = run_dir / "beam_polish"
    beam_root.mkdir(parents=True, exist_ok=True)
    mt_ok = use_mockturtle and mockturtle_opt.is_available()

    local_seen = set(seen_digests or ())
    local_struct = set(seen_struct or ())

    def _eval_op(seed_label: str, seed_elab: str, op_label: str, kind: str, op_arg, work: Path):
        try:
            if kind == "abc":
                code = generate_rtlil_candidate(seed_elab, original_source, top, op_arg, work / "gen")
            else:
                mt_op, post_name = op_arg
                post_cmd = XSAFE_RECIPES[post_name] if post_name else None
                code = mockturtle_opt.generate_mockturtle_candidate(
                    seed_elab,
                    original_source,
                    top,
                    mt_op,
                    work / "gen",
                    post_abc_cmd=post_cmd,
                    abc_rc_text=ABC_DEEPSYN_RC,
                    timeout=op_timeout,
                )
            actual_spec = interface(code, top)
            if actual_spec.signature() != spec.signature():
                return None
            cand_path = work / "candidate.v"
            work.mkdir(parents=True, exist_ok=True)
            cand_path.write_text(code, encoding="utf-8")
            metrics, _ = measure_fn(str(cand_path), work / "synth")
            elab = _extract_elab(code, top) or code
            return {
                "chain": f"{seed_label}->{op_label}",
                "metrics": metrics,
                "path": cand_path,
                "elab": elab,
                "digest": hashlib.sha256(code.strip().encode()).digest(),
                "s_digest": _struct_digest(code),
            }
        except (OSError, RuntimeError, ValueError):
            return None

    def _build_tasks(layer_seeds, abc_ops, mt_ops, include_mt, prefix, skip_repeat_last=False):
        tasks = []
        for s_idx, item in enumerate(layer_seeds):
            sl, se = item["label"], item["elab"]
            last_op = sl.rsplit("->", 1)[-1] if "->" in sl else None
            for op in abc_ops:
                if skip_repeat_last and last_op == op:
                    continue
                tasks.append((sl, se, op, "abc", op, beam_root / f"{prefix}_s{s_idx}_{op}"))
            if include_mt:
                for mt_op, post_name in mt_ops:
                    ol = f"{mt_op}+{post_name}" if post_name else mt_op
                    if skip_repeat_last and last_op == ol:
                        continue
                    tasks.append((sl, se, ol, "mt", (mt_op, post_name), beam_root / f"{prefix}_s{s_idx}_{ol.replace('+', '_')}"))
        return tasks

    def _dispatch(tasks):
        out = []
        with ThreadPoolExecutor(max_workers=n_workers) as pool:
            futs = [pool.submit(_eval_op, *t) for t in tasks]
            for fut in as_completed(futs):
                res = fut.result()
                if res is None:
                    continue
                if res["digest"] in local_seen or res["s_digest"] in local_struct:
                    continue
                local_seen.add(res["digest"])
                local_struct.add(res["s_digest"])
                out.append(res)
        return out

    # Layer 1: size-adapted diverse unique seeds x pruned ABC + optional mockturtle operators
    l1_seeds = _select_l1_seeds(seeds, budget["max_l1_seeds"])
    l1_cands = _dispatch(_build_tasks(l1_seeds, budget["l1_ops"], budget["mt_ops"], mt_ok, "L1"))

    # Layer 2: top Pareto beam elites x focused polishing operators (skipping repeat last-step op)
    # On sequential designs with explicit 'x'/'z' literals, 2-state AIGER `mt-*` candidates often
    # fail 4-state init-'x' BMC, so guarantee `eff_width` non-`mt` Pareto elites survive into Layer 2.
    is_xz_seq = _is_xz_sequential(original_source)
    if is_xz_seq:
        safe_l1 = [c for c in l1_cands if not _chain_uses_mt(c["chain"])]
        beam = select_pareto_beam(safe_l1, baseline, k=eff_width, selection_mode=selection_mode)
    else:
        beam = select_pareto_beam(l1_cands, baseline, k=eff_width, selection_mode=selection_mode)
    l2_seeds = [{"label": b["chain"], "elab": b["elab"]} for b in beam]
    l2_cands = _dispatch(
        _build_tasks(l2_seeds, budget["l2_ops"], budget["mt_ops"], mt_ok and not is_xz_seq, "L2", skip_repeat_last=True)
    )

    all_cands = l1_cands + l2_cands
    # In strict mode, prioritize candidates that strictly shrink area AND keep timing non-worsening
    # (`is_strict_feasible`) ahead of area-tied timing-only candidates so final selection aligns with
    # `sta_verdict`. Keep `weighted` mode behavior unchanged.
    if selection_mode == "strict":
        strict_cands = sorted(
            [
                c for c in all_cands
                if is_strict_feasible(c["metrics"], baseline, max_depth=max_depth)
                and (
                    secondary_eval_fn is not None
                    or strict_incumbent is None
                    or improves(c["metrics"], strict_incumbent, baseline, max_depth, selection_mode="strict")
                )
            ],
            key=lambda c: ppa_cost(c["metrics"], baseline),
        )
        strict_digests = {c["digest"] for c in strict_cands}
        other_cands = sorted(
            [
                c for c in all_cands
                if c["digest"] not in strict_digests
                and improves(c["metrics"], incumbent_best, baseline, max_depth, selection_mode="strict")
            ],
            key=lambda c: ppa_cost(c["metrics"], baseline),
        )
        candidates = strict_cands + other_cands
    else:
        strict_digests = set()
        candidates = sorted(
            [c for c in all_cands if improves(c["metrics"], incumbent_best, baseline, max_depth, selection_mode=selection_mode)],
            key=lambda c: ppa_cost(c["metrics"], baseline),
        )

    records = []
    strict_winners: list[dict] = []
    strict_sig_seen: set[tuple] = set()
    fallback_winner = None
    bad_prefixes: set[str] = set()
    bad_mt_families: set[tuple[str, str]] = set()
    checked = 0
    induction_failures = 0
    collect_limit = max(1, secondary_top_k) if (selection_mode == "strict" and secondary_eval_fn is not None) else 1

    for cand in candidates:
        if checked >= max_verify:
            break
        is_strict_tier = cand["digest"] in strict_digests
        # Stop before entering non-strict tier once at least one strict winner is verified.
        if selection_mode == "strict" and strict_winners and not is_strict_tier:
            break
        chain = cand["chain"]
        # Skip descendants of a chain that already failed equivalence (e.g. broken 4-state reset cone).
        if any(chain.startswith(bp + "->") for bp in bad_prefixes):
            continue
        mt_key = _mt_family_key(chain) if is_xz_seq else None
        if mt_key is not None and mt_key in bad_mt_families:
            continue
        checked += 1
        passed, sec_msg = sec_fn(cand["path"])
        rec = {
            "source": f"beam:{chain}",
            "metrics": cand["metrics"],
            "candidate": cand["path"].relative_to(run_dir).as_posix(),
            "verified": passed,
            "accepted": False,
            "strict_feasible": is_strict_feasible(cand["metrics"], baseline, max_depth=max_depth),
            "message": str(sec_msg)[:240],
        }
        if passed:
            if selection_mode == "strict" and is_strict_tier:
                msig = (
                    round(float(cand["metrics"]["area"]), 4),
                    round(float(cand["metrics"].get("delay_ps") or 0.0), 3),
                    int(cand["metrics"]["depth"]),
                )
                if msig not in strict_sig_seen:
                    strict_sig_seen.add(msig)
                    strict_winners.append(cand)
                records.append(rec)
                if len(strict_winners) >= collect_limit:
                    break
                continue
            rec["accepted"] = True
            fallback_winner = cand
            records.append(rec)
            break
        # Repeated inconclusive gate-level induction is expensive. Only stop
        # when an already proven strict RTL result is available for re-ranking.
        if (selection_mode == "strict" and secondary_eval_fn is not None and verified_seeds
                and "induction did not converge" in str(sec_msg).lower()):
            induction_failures += 1
            if induction_failures >= 3:
                rec["stop_reason"] = "repeated_inconclusive_induction"
                records.append(rec)
                break
        bad_prefixes.add(chain)
        if mt_key is not None:
            bad_mt_families.add(mt_key)
        records.append(rec)

    winner = fallback_winner
    if selection_mode == "strict" and secondary_eval_fn is not None:
        strict_winners.extend(verified_seeds)
    if strict_winners:
        winner = strict_winners[0]
        if secondary_eval_fn is not None:
            winner = _pick_cross_flow(
                strict_winners, baseline, secondary_eval_fn, beam_root / "_cross_flow",
                secondary_top_k, secondary_log if secondary_log is not None else {},
            )
        for rec in records:
            rec["accepted"] = rec["candidate"] == winner["path"].relative_to(run_dir).as_posix() and rec["verified"]

    if winner is None and not records and all_cands:
        top = min(all_cands, key=lambda c: ppa_cost(c["metrics"], baseline))
        records.append({
            "source": f"beam:{top['chain']}",
            "metrics": top["metrics"],
            "candidate": top["path"].relative_to(run_dir).as_posix(),
            "verified": False,
            "accepted": False,
            "message": f"Explored {len(all_cands)} unique beam candidates; none strictly improved incumbent",
        })
    return winner, records
