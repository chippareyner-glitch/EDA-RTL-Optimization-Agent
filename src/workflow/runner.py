"""LangGraph multi-phase RTL optimization workflow (RTLScout + Dr. RTL)."""

import hashlib
import json
from pathlib import Path
import re
import sqlite3
from time import perf_counter
from uuid import uuid4

from langgraph.graph import END, START, StateGraph

from src.config import opt_config
from src.optimizer.experience import ExperienceStore, fingerprint
from src.optimizer.llm_client import DeepSeekClient, ModelUnavailable
from src.optimizer.local_rules import (
    RTLIL_ARITH_RULES,
    RTLIL_SYNTH_RULES,
    SOURCE_RULES,
    keep_other_configurations,
)
from src.optimizer.opt_engine import OptEngine
from src.optimizer.reflector import diagnostic
from src.optimizer.rtlil_arith import generate_rtlil_candidate
from src.tools.equiv_checker import EquivalenceChecker
from src.tools.formal_checker import FormalChecker
from src.tools.synth_evaluator import SynthEvaluator
from src.utils.verilog_helper import (
    describe_signature_diff,
    interface,
    quick_syntax_check,
    top_name,
    uncomment,
)
from src.workflow.state import ElitePool, RunState, improves


OBJECTIVE_CYCLE = ("area_and_delay", "area", "delay")


def _read_critical_path(synth_folder):
    summary_file = Path(synth_folder) / "timing_summary.json"
    if summary_file.is_file():
        try:
            return json.loads(summary_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
    return None


def _extract_elab_module(wrapped_code, top):
    """Recover standalone `<top>` module from `<top>__mapped` or single-module netlist for phase chaining."""
    mapped_name = f"{top}__mapped"
    match = re.search(rf"\bmodule\s+{re.escape(mapped_name)}\b.*?\bendmodule\b", wrapped_code, re.S)
    if match:
        return re.sub(rf"(\bmodule\s+){re.escape(mapped_name)}\b", rf"\g<1>{top}", match.group(), count=1) + "\n"
    single = re.search(rf"\bmodule\s+{re.escape(top)}\b.*?\bendmodule\b", wrapped_code, re.S)
    if single and "eda_gold_" not in single.group() and "eda_opt_" not in single.group():
        return single.group() + "\n"
    return None


def run_case(rtl, out, *, top=None, tb=None, backend="local", rounds=10,
             max_depth=None, token_limit=64000, candidates=(), model_rounds=2,
             experience_path=None, polish_after_model=False):
    start = perf_counter()
    rtl = Path(rtl).resolve()
    source = rtl.read_text(encoding="utf-8-sig")
    top = top or top_name(source)
    spec = interface(source, top)
    out = Path(out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    run_dir = out / "runs"
    run_dir.mkdir(exist_ok=True)
    run_dir = run_dir / uuid4().hex
    run_dir.mkdir()
    gold = run_dir / "baseline.v"
    gold.write_bytes(rtl.read_bytes())

    client = None
    optimizer = None
    model_status = "disabled"
    if backend == "deepseek" or (backend == "hybrid" and model_rounds):
        try:
            client = DeepSeekClient(token_limit=token_limit)
            optimizer = OptEngine(client, top)
            model_status = "ready"
        except ModelUnavailable as exc:
            if backend == "deepseek":
                raise
            model_status = diagnostic(exc)

    store = None
    experience_error = None
    if experience_path is not None and optimizer:
        try:
            store = ExperienceStore(experience_path)
        except (OSError, sqlite3.Error) as exc:
            experience_error = diagnostic(exc)
    design_id = fingerprint(source) if store else None
    design_family = out.name if top.lower() in {"topmodule", "top", "dut"} else top

    supplied = [("supplied:" + Path(p).name, Path(p).read_text(encoding="utf-8-sig")) for p in candidates]
    seen = {hashlib.sha256(source.strip().encode()).digest()}

    def _struct_digest(text):
        normalized = re.sub(r"\s+", " ", uncomment(text)).strip()
        return hashlib.sha256(normalized.encode()).digest()

    seen_struct = {_struct_digest(source)}
    gold_compiles = quick_syntax_check(source, top, run_dir) is None
    synth = SynthEvaluator()
    formal = FormalChecker()
    sim = EquivalenceChecker()
    elaboration_cache = {}

    # Mutable campaign state across graph nodes for composable phases & ElitePool
    ctx = {
        "supplied_idx": 0,
        "src_rule_idx": 0,
        "arith_idx": 0,
        "synth_idx": 0,
        "local_rounds": 0,
        "local_done": False,
        "llm_calls": 0,
        "llm_failed": None,
        "repair_seed": None,
        "model_seed": None,
        "hints": {},
        "anti_hints": {},
        "repeat_streak": 0,
        "formal_timeouts": 0,
        "model_polish_pool": [],
        "deferred_arith_seeds": [],
        "phase4_seeded_digests": set(),
        "working_source": source,
        "working_elab": source,
        "working_metrics": None,
        "working_cp": None,
        "elite": None,
    }

    def _generate_llm_checked(seed_text, hist, failed_code, cp, obj, lessons, hints, anti_hints):
        repair_err = None
        curr_failed = failed_code
        dup_hits = 0
        max_tries = 1 + min(2, opt_config.max_reflection_retries)
        for attempt in range(max_tries):
            cur_obj = OBJECTIVE_CYCLE[(OBJECTIVE_CYCLE.index(obj) + attempt) % len(OBJECTIVE_CYCLE)] if obj in OBJECTIVE_CYCLE else obj
            try:
                code = optimizer.optimize(
                    seed_text,
                    hist,
                    curr_failed,
                    critical_path=cp,
                    objective=cur_obj,
                    lessons=lessons,
                    repair_error=repair_err,
                    experience=hints if store else None,
                    experience_warnings=anti_hints if store else None,
                )
                digest = hashlib.sha256(code.strip().encode()).digest()
                s_digest = _struct_digest(code)
                if digest in seen or s_digest in seen_struct:
                    curr_failed = code
                    dup_hits += 1
                    msg = "Repeated RTL; skipped duplicate verification"
                    if dup_hits >= 2 or ctx["repeat_streak"] >= 1:
                        ctx["repeat_streak"] += 1
                        raise ValueError(msg)
                    repair_err = msg
                    continue
                actual_spec = interface(code, top)
                if actual_spec.signature() != spec.signature():
                    diff = describe_signature_diff(spec, actual_spec)
                    curr_failed = code
                    raise ValueError(f"Top port or parameter signature mismatch ({diff})")
                if gold_compiles:
                    syn_err = quick_syntax_check(code, top, run_dir)
                    if syn_err:
                        curr_failed = code
                        raise ValueError(syn_err)
                ctx["repeat_streak"] = 0
                return code
            except ModelUnavailable:
                raise
            except ValueError as exc:
                repair_err = str(exc)
                if "Repeated RTL" in repair_err and (dup_hits >= 2 or ctx["repeat_streak"] >= 1):
                    raise
                if attempt == max_tries - 1:
                    raise

    def measure(path, folder):
        m = synth.evaluate(path, top, folder)
        return {"area": m.area, "depth": m.depth}, _read_critical_path(folder)

    def baseline(state):
        m, cp = measure(gold, run_dir / "baseline_synth")
        elite = ElitePool(m)
        elite.add("baseline", source, m, path=gold)
        ctx["working_metrics"] = dict(m)
        ctx["working_cp"] = cp
        ctx["elite"] = elite
        return {
            "baseline": m,
            "best": m,
            "path": str(gold),
            "working_source": source,
            "critical_path": cp or {},
            "history": [],
            "round": 0,
            "stop": False,
        }

    def _next_local_candidate(folder):
        """Yield next applicable (label, verilog_code, raw_unwrapped_source_or_None) from 4 phases."""
        # Phase 0: User-supplied candidates
        while ctx["supplied_idx"] < len(supplied):
            label, code = supplied[ctx["supplied_idx"]]
            ctx["supplied_idx"] += 1
            return label, code, code

        # Phase 1: Composable structural RTL rewrites on `working_source`
        base_clean = uncomment(ctx["working_source"])
        while ctx["src_rule_idx"] < len(SOURCE_RULES):
            rlabel, rule_fn = SOURCE_RULES[ctx["src_rule_idx"]]
            ctx["src_rule_idx"] += 1
            rewritten = rule_fn(ctx["working_source"], top)
            if rewritten != base_clean:
                digest = hashlib.sha256(rewritten.strip().encode()).digest()
                if digest not in seen and _struct_digest(rewritten) not in seen_struct:
                    return rlabel, rewritten, rewritten

        # Phase 2 & 3: RTLIL arithmetic architecture sweep (@arithmetic_optimized) on `working_source`
        while ctx["arith_idx"] < len(RTLIL_ARITH_RULES):
            mode = RTLIL_ARITH_RULES[ctx["arith_idx"]]
            ctx["arith_idx"] += 1
            try:
                code = generate_rtlil_candidate(
                    ctx["working_source"], source, top, mode, folder / f"gen_{mode}",
                    elaboration_cache=elaboration_cache,
                )
                return mode, code, None
            except ValueError:
                continue

        # Phase 4: X-safe gate-level portfolio refinement (@abc_optimized) on best `working_elab`!
        while ctx["synth_idx"] < len(RTLIL_SYNTH_RULES):
            mode = RTLIL_SYNTH_RULES[ctx["synth_idx"]]
            ctx["synth_idx"] += 1
            try:
                ctx["phase4_seeded_digests"].add(_struct_digest(ctx["working_elab"]))
                code = generate_rtlil_candidate(
                    ctx["working_elab"], source, top, mode, folder / f"gen_{mode}",
                    elaboration_cache=elaboration_cache,
                )
                return mode, code, None
            except ValueError:
                continue

        return None, None, None

    def generate(state):
        nonlocal model_status, experience_error
        i = state["round"] + 1
        label = "deepseek" if backend == "deepseek" else "local"
        ctx["model_seed"] = None
        ctx["hints"] = {}
        ctx["anti_hints"] = {}
        clean_metrics = {"prescreen_metrics": {}, "prescreen_cp": {}}
        try:
            folder = run_dir / f"round_{i}"
            folder.mkdir()
            picked = (None, None, None)
            if backend == "deepseek" and ctx["supplied_idx"] < len(supplied):
                supplied_label, code = supplied[ctx["supplied_idx"]]
                ctx["supplied_idx"] += 1
                picked = (supplied_label, code, code)
            elif backend != "deepseek" and not ctx["local_done"] and ctx["local_rounds"] < rounds:
                ctx["local_rounds"] += 1
                picked = _next_local_candidate(folder)
                if picked[0] is None:
                    ctx["local_rounds"] -= 1
                    ctx["local_done"] = True

            if picked[0] is None and (backend == "deepseek" or
                    (backend == "hybrid" and optimizer and ctx["llm_calls"] < model_rounds)):
                obj = OBJECTIVE_CYCLE[ctx["llm_calls"] % len(OBJECTIVE_CYCLE)]
                ctx["llm_calls"] += 1
                label = "deepseek" if backend == "deepseek" else f"llm-{obj}"
                model_status = "attempted"
                seed = ctx["repair_seed"]
                if seed is None:
                    if backend == "hybrid" and ctx["llm_calls"] == 1:
                        seed = (ctx["working_source"], ctx["working_metrics"], ctx["working_cp"])
                    else:
                        prior = ctx["elite"].sample_seed()
                        prior_path = Path(prior["path"])
                        timing_dir = run_dir / "baseline_synth" if prior_path == gold else prior_path.parent / "synth"
                        seed = (prior["code"], prior["metrics"], _read_critical_path(timing_dir))
                ctx["model_seed"] = seed
                if store:
                    try:
                        bundle = store.retrieve_bundle(design_id, seed[0], design_family=design_family)
                        ctx["hints"] = bundle["skills"]
                        ctx["anti_hints"] = bundle["do_not_use"]
                    except (OSError, sqlite3.Error) as exc:
                        experience_error = diagnostic(exc)
                history = state["history"] or [{
                    "message": f"Baseline area={state['baseline']['area']}, depth={state['baseline']['depth']}"
                }]
                code = _generate_llm_checked(
                    seed[0], history, ctx["llm_failed"], seed[2], obj,
                    ctx["elite"].lessons, ctx["hints"], ctx["anti_hints"],
                )
                model_status = "candidate_generated"
                picked = (label, code, code)

            label, code, raw_src = picked
            if label is None:
                return {"label": "exhausted", "stop": True}

            path = folder / "candidate.v"
            digest = hashlib.sha256(code.strip().encode()).digest()
            s_digest = _struct_digest(code)
            if digest in seen or s_digest in seen_struct:
                raise ValueError("Repeated RTL; skipped duplicate verification")
            seen.add(digest)
            seen_struct.add(s_digest)
            actual_spec = interface(code, top)
            if actual_spec.signature() != spec.signature():
                diff = describe_signature_diff(spec, actual_spec)
                raise ValueError(f"Top port or parameter signature mismatch ({diff})")
            if spec.parameters and raw_src is not None:
                (folder / "proposal.v").write_text(code, encoding="utf-8")
                code = keep_other_configurations(source, code, top)
            path.write_text(code, encoding="utf-8")
            return {
                **clean_metrics,
                "round": i,
                "label": label,
                "candidate": str(path),
                "candidate_raw_source": raw_src or "",
                "verified": False,
                "message": "",
                "stop": False,
            }
        except (ValueError, RuntimeError, OSError) as exc:
            if isinstance(exc, ModelUnavailable):
                model_status = diagnostic(exc)
            return {
                **clean_metrics,
                "round": i,
                "label": label,
                "candidate": "",
                "candidate_raw_source": "",
                "verified": False,
                "message": diagnostic(exc),
                "stop": isinstance(exc, ModelUnavailable),
            }

    def _run_sec(path):
        """Fail-fast SEC pyramid: run <1s simulation before formal SAT when a TB exists.

        Trips a per-case circuit breaker after 2 formal timeouts so hard hidden designs
        do not waste 60s x N while strictly preserving formal equivalence (never accepts unproven RTL).
        """
        sim_msg = None
        if tb:
            passed, sim_msg = sim.verify(str(gold), str(path), top, str(tb), str(path.parent / "sim"))
            if not passed:
                checks = {
                    "formal": "Skipped after fast simulation mismatch",
                    "simulation": sim_msg,
                }
                (path.parent / "checks.json").write_text(json.dumps(checks, indent=2), encoding="utf-8")
                return False, sim_msg
        if ctx["formal_timeouts"] >= 2:
            msg = "Skipped formal check after repeated timeouts on this design (unproven; safe fallback preserved)"
            checks = {"formal": msg, "simulation": sim_msg}
            (path.parent / "checks.json").write_text(json.dumps(checks, indent=2), encoding="utf-8")
            return False, msg

        passed, formal_msg = formal.verify(gold, path, top, path.parent / "formal")
        if not passed and "timed out" in str(formal_msg).lower():
            ctx["formal_timeouts"] += 1
        checks = {"formal": formal_msg, "simulation": sim_msg}
        (path.parent / "checks.json").write_text(json.dumps(checks, indent=2), encoding="utf-8")
        return passed, (formal_msg if not passed else (sim_msg or formal_msg))

    def verify(state):
        path = Path(state["candidate"])
        if backend != "deepseek" and not state.get("candidate_raw_source"):
            try:
                synth_dir = path.parent / "synth"
                metrics, cp = measure(str(path), synth_dir)
            except (OSError, RuntimeError, ValueError) as exc:
                return {
                    "verified": False,
                    "prescreen_metrics": {},
                    "prescreen_cp": {},
                    "message": diagnostic(exc),
                }
            if not improves(metrics, state["best"], state["baseline"], max_depth):
                return {
                    "verified": False,
                    "prescreen_metrics": metrics,
                    "prescreen_cp": cp or {},
                    "message": f"Area={metrics['area']}, depth={metrics['depth']}; skipped SEC (does not beat incumbent)",
                }
            passed, message = _run_sec(path)
            return {
                "verified": passed,
                "prescreen_metrics": metrics,
                "prescreen_cp": cp or {},
                "message": diagnostic(message),
            }

        passed, message = _run_sec(path)
        return {
            "verified": passed,
            "prescreen_metrics": {},
            "prescreen_cp": {},
            "message": diagnostic(message),
        }

    def assess(state):
        nonlocal experience_error
        if state.get("label") == "exhausted" and state.get("stop"):
            return {"stop": True}
        candidate_path = state.get("candidate")
        entry = {
            "round": state["round"],
            "source": state["label"],
            "verified": state["verified"],
            "candidate": Path(candidate_path).relative_to(run_dir).as_posix() if candidate_path else None,
            "accepted": False,
            "message": state["message"],
        }
        update = {}
        metrics = state.get("prescreen_metrics") or None
        cp = state.get("prescreen_cp") or None
        if metrics:
            entry["metrics"] = metrics
        if cp:
            entry["critical_path"] = cp
        seed = ctx["model_seed"]
        if seed:
            entry["parent_fingerprint"] = fingerprint(seed[0])
            entry["parent_metrics"] = seed[1]
            if store:
                entry["experience_used"] = list(ctx["hints"])
                if ctx["anti_hints"]:
                    entry["anti_patterns_used"] = list(ctx["anti_hints"])
        if state["verified"]:
            try:
                if not metrics:
                    synth_dir = Path(candidate_path).parent / "synth"
                    metrics, cp = measure(candidate_path, synth_dir)
                entry["metrics"] = metrics
                if cp:
                    entry["critical_path"] = cp
                entry["accepted"] = improves(metrics, state["best"], state["baseline"], max_depth)
                entry["message"] = f"Area={metrics['area']}, depth={metrics['depth']}; " + (
                    "new best"
                    if entry["accepted"]
                    else "did not improve the incumbent under the depth constraint"
                )
                raw_src = state.get("candidate_raw_source") or ""
                limit = state["baseline"]["depth"] if max_depth is None else max_depth

                # Record feasible verified designs into ElitePool
                if metrics["depth"] <= limit and (
                    max_depth is not None or metrics["area"] <= state["baseline"]["area"] + 1e-9
                ):
                    seed_code = raw_src or Path(candidate_path).read_text(encoding="utf-8")
                    ctx["elite"].add(state["label"], seed_code, metrics, path=candidate_path)
                    # Collect verified model/supplied raw RTL for optional post-model Phase 4 gate polish.
                    if raw_src and (
                        seed is not None or str(state["label"]).startswith("supplied:")
                    ):
                        ctx["model_polish_pool"].append({
                            "label": state["label"],
                            "raw_source": raw_src,
                            "metrics": dict(metrics),
                            "accepted": entry["accepted"],
                            "path": candidate_path,
                        })

                # Composable Phase 1 chaining: advance `working_source` if source rewrite is non-worsening
                if raw_src and metrics["depth"] <= limit and metrics["area"] <= ctx["working_metrics"]["area"] + 1e-9:
                    ctx["working_source"] = raw_src
                    ctx["working_elab"] = raw_src
                    ctx["working_metrics"] = dict(metrics)
                    ctx["working_cp"] = cp

                if entry["accepted"]:
                    update = {"best": metrics, "path": candidate_path}
                    if cp:
                        update["critical_path"] = cp
                    if raw_src:
                        ctx["working_elab"] = raw_src
                    else:
                        extracted = _extract_elab_module(
                            Path(candidate_path).read_text(encoding="utf-8"), top
                        )
                        if extracted:
                            ctx["working_elab"] = extracted
            except (OSError, RuntimeError, ValueError) as exc:
                entry["message"] = diagnostic(exc)

        # Deferred pruning (Phase 20 reuse): keep depth-feasible cmp-sub-* seeds whose raw area
        # stayed near baseline so Phase 4b (`xsafe-deepsyn` / `xsafe-deep-simp`) can recover area.
        if (
            backend != "deepseek"
            and candidate_path
            and metrics
            and str(state["label"]).startswith("cmp-sub-")
            and (state["verified"] or "skipped sec" in str(state.get("message", "")).lower())
        ):
            limit = state["baseline"]["depth"] if max_depth is None else max_depth
            if metrics["depth"] <= limit and metrics["area"] <= state["baseline"]["area"] * 1.15:
                extracted_def = _extract_elab_module(
                    Path(candidate_path).read_text(encoding="utf-8"), top
                )
                if extracted_def:
                    ctx["deferred_arith_seeds"].append({
                        "label": state["label"],
                        "raw_source": extracted_def,
                        "metrics": dict(metrics),
                        "digest": _struct_digest(extracted_def),
                    })

        if seed:
            if not state["verified"] and candidate_path:
                prop = Path(candidate_path).with_name("proposal.v")
                ctx["llm_failed"] = (prop if prop.is_file() else Path(candidate_path)).read_text(encoding="utf-8")
                ctx["repair_seed"] = seed
            elif state["verified"]:
                ctx["llm_failed"] = None
                ctx["repair_seed"] = None

            if store and ctx["hints"] and candidate_path:
                try:
                    store.record_outcome(
                        list(ctx["hints"]),
                        succeeded=bool(state["verified"]),
                        improved=bool(entry["accepted"]),
                        design_key=design_family or design_id,
                    )
                except (OSError, sqlite3.Error) as exc:
                    experience_error = diagnostic(exc)

            if store and entry["accepted"] and optimizer.proposed_skill:
                try:
                    skill_id = store.record(
                        optimizer.proposed_skill, design_id, seed[0], state["candidate_raw_source"],
                        seed[1], entry["metrics"], str(Path(candidate_path).with_name("checks.json")),
                        design_family=design_family,
                    )
                    if skill_id:
                        entry["experience_recorded"] = skill_id
                except (OSError, sqlite3.Error) as exc:
                    experience_error = diagnostic(exc)

        ctx["elite"].record_lesson(
            state["round"],
            state["label"],
            state["verified"],
            entry["accepted"],
            metrics,
            state["baseline"],
            entry["message"],
        )
        return {**update, "history": state["history"] + [entry]}

    round_limit = rounds + (model_rounds if backend == "hybrid" and optimizer else 0)
    flow = StateGraph(RunState)
    for node in (baseline, generate, verify, assess):
        flow.add_node(node.__name__, node)
    flow.add_edge(START, "baseline")
    flow.add_conditional_edges("baseline", lambda s: "generate" if round_limit else END)
    flow.add_conditional_edges(
        "generate",
        lambda s: END if (s.get("stop") and s.get("label") == "exhausted") else ("verify" if s["candidate"] else "assess"),
    )
    flow.add_edge("verify", "assess")
    flow.add_conditional_edges("assess", lambda s: END if s["stop"] or s["round"] >= round_limit else "generate")
    state = flow.compile().invoke({}, {"recursion_limit": 4 * max(round_limit, 1) + 16})

    def _run_polish_pass(seeds, recipes, prefix, tag):
        records = []
        for s_idx, item in enumerate(seeds, start=1):
            for mode in recipes:
                pdir = run_dir / f"{prefix}_{s_idx}_{mode}"
                pdir.mkdir(parents=True, exist_ok=True)
                rec = {
                    "seed_label": item["label"],
                    "seed_metrics": item["metrics"],
                    "source": f"{tag}:{mode}",
                    "verified": False,
                    "accepted": False,
                }
                try:
                    code = generate_rtlil_candidate(
                        item["raw_source"], source, top, mode, pdir / "gen",
                        elaboration_cache=elaboration_cache,
                    )
                    cd = hashlib.sha256(code.strip().encode()).digest()
                    sd = _struct_digest(code)
                    if cd in seen or sd in seen_struct:
                        rec["message"] = "Repeated RTL; skipped duplicate"
                        records.append(rec)
                        continue
                    seen.add(cd)
                    seen_struct.add(sd)
                    actual_spec = interface(code, top)
                    if actual_spec.signature() != spec.signature():
                        rec["message"] = f"Top port or parameter signature mismatch ({describe_signature_diff(spec, actual_spec)})"
                        records.append(rec)
                        continue
                    cand_path = pdir / "candidate.v"
                    cand_path.write_text(code, encoding="utf-8")
                    metrics, _ = measure(str(cand_path), pdir / "synth")
                    rec["metrics"] = metrics
                    rec["candidate"] = cand_path.relative_to(run_dir).as_posix()
                    if not improves(metrics, state["best"], state["baseline"], max_depth):
                        rec["message"] = f"Area={metrics['area']}, depth={metrics['depth']}; skipped SEC (does not beat incumbent)"
                        records.append(rec)
                        continue
                    passed, sec_msg = _run_sec(cand_path)
                    rec["verified"] = passed
                    rec["message"] = diagnostic(sec_msg)
                    if passed:
                        rec["accepted"] = True
                        state["best"] = metrics
                        state["path"] = str(cand_path)
                        rec["message"] = f"Area={metrics['area']}, depth={metrics['depth']}; new best ({tag})"
                except (OSError, RuntimeError, ValueError) as exc:
                    rec["message"] = diagnostic(exc)
                records.append(rec)
        return records

    deferred_polish = []
    if backend != "deepseek" and ctx["deferred_arith_seeds"]:
        deferred_seen = set(ctx["phase4_seeded_digests"])
        deferred_seeds = []
        # Deduplicate and keep up to 3 promising depth-feasible cmp-sub-* seeds not yet run through Phase 4.
        for item in sorted(
            ctx["deferred_arith_seeds"],
            key=lambda x: (x["metrics"]["area"], x["metrics"]["depth"]),
        ):
            if item["digest"] in deferred_seen:
                continue
            deferred_seen.add(item["digest"])
            deferred_seeds.append(item)
            if len(deferred_seeds) >= 3:
                break
        if deferred_seeds:
            deferred_polish = _run_polish_pass(
                deferred_seeds, ("xsafe-deepsyn", "xsafe-deep-simp"), "deferred_polish", "deferred-polish"
            )

    post_polish = []
    if polish_after_model and ctx["model_polish_pool"]:
        # Pick up to 2 unique verified model/supplied raw-source seeds:
        # (1) current incumbent if it came from the pool, (2) lowest-area feasible candidate.
        pool = ctx["model_polish_pool"]
        limit = state["baseline"]["depth"] if max_depth is None else max_depth
        ranked_pool = sorted(
            pool,
            key=lambda item: (
                item["metrics"]["area"],
                item["metrics"]["depth"],
            ),
        )
        seeds = []
        seen_seed_digests = set()
        for item in [x for x in pool if x["path"] == state["path"]] + ranked_pool:
            if item["metrics"]["depth"] > limit:
                continue
            sd = _struct_digest(item["raw_source"])
            if sd in seen_seed_digests:
                continue
            seen_seed_digests.add(sd)
            seeds.append(item)
            if len(seeds) >= 2:
                break
        post_polish = _run_polish_pass(seeds, RTLIL_SYNTH_RULES, "post_polish", "post-polish")

    dest = run_dir / "optimized.v"
    dest.write_bytes(Path(state["path"]).read_bytes())
    fallback = state["path"] == str(gold)
    if fallback:
        checks = {
            "formal": "Identity: final RTL is byte-for-byte equal to the saved reference.",
            "simulation": None,
        }
        if tb:
            passed, checks["simulation"] = sim.verify(
                str(gold), str(dest), top, str(tb), str(run_dir / "final_sim")
            )
            if not passed:
                raise RuntimeError("Final baseline simulation failed: " + checks["simulation"])
    else:
        checks = json.loads(Path(state["path"]).with_name("checks.json").read_text(encoding="utf-8"))

    result = {
        "top": top,
        "source_sha256": hashlib.sha256(rtl.read_bytes()).hexdigest(),
        "final_sha256": hashlib.sha256(dest.read_bytes()).hexdigest(),
        "final_checks": checks,
        "backend": backend,
        "model": (client.active_model if isinstance(getattr(client, "active_model", None), str) else client.config.model) if client else None,
        "baseline": state["baseline"],
        "final": state["best"],
        "selection": "baseline_fallback" if fallback else "verified_candidate",
        "depth_limit": state["baseline"]["depth"] if max_depth is None else max_depth,
        "meets_depth_limit": state["best"]["depth"] <= (
            state["baseline"]["depth"] if max_depth is None else max_depth
        ),
        "testbench": Path(tb).name if tb else None,
        "elite_pool_size": len(ctx["elite"].entries) if ctx["elite"] else 0,
        "lessons": list(ctx["elite"].lessons) if ctx["elite"] else [],
        "rounds": state["history"],
        "deferred_polish": deferred_polish,
        "post_polish": post_polish,
        "local_rounds": ctx["local_rounds"],
        "model_rounds": ctx["llm_calls"],
        "model_status": model_status,
        "experience_error": experience_error,
        "api_attempts": client.attempts if client else 0,
        "prompt_tokens": client.prompt_tokens if client else 0,
        "completion_tokens": client.completion_tokens if client else 0,
        "usage_unknown": client.usage_unknown if client else False,
        "runtime_s": round(perf_counter() - start, 3),
        "optimized_file": "optimized.v",
    }
    (run_dir / "report.json").write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    return result, run_dir
