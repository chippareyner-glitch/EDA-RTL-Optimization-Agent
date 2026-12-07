"""LangGraph multi-phase RTL optimization workflow (RTLScout + Dr. RTL)."""

import hashlib
import json
from pathlib import Path
import re
from time import perf_counter
from uuid import uuid4

from langgraph.graph import END, START, StateGraph

from src.config import opt_config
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
    """Recover standalone `<top>` module from `<top>__mapped` netlist for phase chaining."""
    mapped_name = f"{top}__mapped"
    match = re.search(rf"\bmodule\s+{re.escape(mapped_name)}\b.*?\bendmodule\b", wrapped_code, re.S)
    if not match:
        return None
    return re.sub(rf"(\bmodule\s+){re.escape(mapped_name)}\b", rf"\g<1>{top}", match.group(), count=1) + "\n"


def run_case(rtl, out, *, top=None, tb=None, backend="local", rounds=10,
             max_depth=None, token_limit=64000, candidates=()):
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
    if backend == "deepseek":
        client = DeepSeekClient(token_limit=token_limit)
        optimizer = OptEngine(client, top)
    elif backend == "hybrid":
        try:
            client = DeepSeekClient(token_limit=token_limit)
            optimizer = OptEngine(client, top)
        except ModelUnavailable:
            client = None
            optimizer = None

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

    # Mutable campaign state across graph nodes for composable phases & ElitePool
    ctx = {
        "supplied_idx": 0,
        "src_rule_idx": 0,
        "arith_idx": 0,
        "synth_idx": 0,
        "llm_calls": 0,
        "llm_history": [],
        "llm_failed": None,
        "working_source": source,
        "working_elab": source,
        "working_metrics": None,
        "best_cp": {},
        "elite": None,
    }

    def _generate_llm_checked(seed_text, hist, failed_code, cp, obj, lessons):
        repair_err = None
        curr_failed = failed_code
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
                )
                digest = hashlib.sha256(code.strip().encode()).digest()
                s_digest = _struct_digest(code)
                if digest in seen or s_digest in seen_struct:
                    curr_failed = code
                    raise ValueError("Repeated RTL; skipped duplicate verification")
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
                return code
            except ModelUnavailable:
                raise
            except ValueError as exc:
                repair_err = str(exc)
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
        ctx["best_cp"] = cp or {}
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
                    ctx["working_source"], source, top, mode, folder / f"gen_{mode}"
                )
                return mode, code, None
            except ValueError:
                continue

        # Optional Hybrid Phase: Elite-Pool + Repair-Aware LLM exploration before final gate polish
        if backend == "hybrid" and optimizer and ctx["llm_calls"] < 2:
            ctx["llm_calls"] += 1
            if ctx["llm_failed"]:
                seed_code = ctx["working_source"]
            else:
                seed_entry = ctx["elite"].sample_seed()
                seed_code = seed_entry["code"] if seed_entry else ctx["working_source"]
            obj = OBJECTIVE_CYCLE[(ctx["llm_calls"] - 1) % len(OBJECTIVE_CYCLE)]
            try:
                code = _generate_llm_checked(
                    seed_code,
                    ctx["llm_history"],
                    ctx["llm_failed"],
                    ctx["best_cp"] or _read_critical_path(run_dir / "baseline_synth"),
                    obj,
                    ctx["elite"].lessons,
                )
                return f"llm-{obj}", code, code
            except ModelUnavailable:
                # Never let transient API unavailability abort deterministic Phase 4 gate polish.
                ctx["llm_calls"] = 999

        # Phase 4: X-safe gate-level portfolio refinement (@abc_optimized) on best `working_elab`!
        while ctx["synth_idx"] < len(RTLIL_SYNTH_RULES):
            mode = RTLIL_SYNTH_RULES[ctx["synth_idx"]]
            ctx["synth_idx"] += 1
            try:
                code = generate_rtlil_candidate(
                    ctx["working_elab"], source, top, mode, folder / f"gen_{mode}"
                )
                return mode, code, None
            except ValueError:
                continue

        return None, None, None

    def generate(state):
        i = state["round"] + 1
        folder = run_dir / f"round_{i}"
        folder.mkdir()
        label = "deepseek" if backend == "deepseek" else "local"
        try:
            raw_source = ""
            prewrapped = False
            if backend == "deepseek":
                if ctx["supplied_idx"] < len(supplied):
                    label, code = supplied[ctx["supplied_idx"]]
                    ctx["supplied_idx"] += 1
                    raw_source = code
                else:
                    last = state["history"][-1] if state["history"] else {}
                    failed = None
                    if last.get("candidate") and not last.get("verified"):
                        failed = (run_dir / last["candidate"]).read_text(encoding="utf-8")
                    hist = state["history"] or [{
                        "message": f"Baseline area={state['baseline']['area']}, depth={state['baseline']['depth']}"
                    }]
                    if failed:
                        best_input = Path(state["path"]).with_name("proposal.v")
                        if not best_input.is_file():
                            best_input = Path(state["path"])
                        seed_text = best_input.read_text(encoding="utf-8")
                    else:
                        seeded = ctx["elite"].sample_seed() if ctx["elite"] else None
                        seed_text = seeded["code"] if seeded else source
                    obj = OBJECTIVE_CYCLE[(i - 1) % len(OBJECTIVE_CYCLE)]
                    code = _generate_llm_checked(
                        seed_text,
                        hist,
                        failed,
                        state.get("critical_path"),
                        obj,
                        ctx["elite"].lessons if ctx["elite"] else None,
                    )
                    raw_source = code
            else:
                picked_label, code, raw_src = _next_local_candidate(folder)
                if picked_label is None:
                    return {
                        "round": state["round"],
                        "label": "exhausted",
                        "candidate": "",
                        "candidate_raw_source": "",
                        "verified": False,
                        "message": "",
                        "stop": True,
                    }
                label = picked_label
                raw_source = raw_src or ""
                prewrapped = raw_src is None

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
            if spec.parameters and not prewrapped:
                (folder / "proposal.v").write_text(code, encoding="utf-8")
                code = keep_other_configurations(source, code, top)
            path.write_text(code, encoding="utf-8")
            return {
                "round": i,
                "label": label,
                "candidate": str(path),
                "candidate_raw_source": raw_source,
                "verified": False,
                "message": "",
                "stop": False,
            }
        except (ValueError, RuntimeError, OSError) as exc:
            return {
                "round": i,
                "label": label,
                "candidate": "",
                "candidate_raw_source": "",
                "verified": False,
                "message": diagnostic(exc),
                "stop": isinstance(exc, ModelUnavailable),
            }

    def _run_sec(path):
        """Fail-fast SEC pyramid: run <1s simulation before formal SAT when a TB exists."""
        if tb:
            passed, sim_msg = sim.verify(str(gold), str(path), top, str(tb), str(path.parent / "sim"))
            if not passed:
                checks = {
                    "formal": "Skipped after fast simulation mismatch",
                    "simulation": sim_msg,
                }
                (path.parent / "checks.json").write_text(json.dumps(checks, indent=2), encoding="utf-8")
                return False, sim_msg
            passed, formal_msg = formal.verify(gold, path, top, path.parent / "formal")
            checks = {"formal": formal_msg, "simulation": sim_msg}
            (path.parent / "checks.json").write_text(json.dumps(checks, indent=2), encoding="utf-8")
            return passed, formal_msg if not passed else sim_msg

        passed, formal_msg = formal.verify(gold, path, top, path.parent / "formal")
        checks = {"formal": formal_msg, "simulation": None}
        (path.parent / "checks.json").write_text(json.dumps(checks, indent=2), encoding="utf-8")
        return passed, formal_msg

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

                # Composable Phase 1 chaining: advance `working_source` if source rewrite is non-worsening
                if raw_src and metrics["depth"] <= limit and metrics["area"] <= ctx["working_metrics"]["area"] + 1e-9:
                    ctx["working_source"] = raw_src
                    ctx["working_elab"] = raw_src
                    ctx["working_metrics"] = dict(metrics)

                if entry["accepted"]:
                    update = {"best": metrics, "path": candidate_path}
                    if cp:
                        update["critical_path"] = cp
                        ctx["best_cp"] = cp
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

        if state["label"].startswith("llm-"):
            ctx["llm_history"].append(entry)
            if not state["verified"] and candidate_path:
                prop = Path(candidate_path).with_name("proposal.v")
                ctx["llm_failed"] = (prop if prop.is_file() else Path(candidate_path)).read_text(encoding="utf-8")
            else:
                ctx["llm_failed"] = None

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

    flow = StateGraph(RunState)
    for node in (baseline, generate, verify, assess):
        flow.add_node(node.__name__, node)
    flow.add_edge(START, "baseline")
    flow.add_conditional_edges("baseline", lambda s: "generate" if rounds else END)
    flow.add_conditional_edges(
        "generate",
        lambda s: END if (s.get("stop") and s.get("label") == "exhausted") else ("verify" if s["candidate"] else "assess"),
    )
    flow.add_edge("verify", "assess")
    flow.add_conditional_edges("assess", lambda s: END if s["stop"] or s["round"] >= rounds else "generate")
    state = flow.compile().invoke({}, {"recursion_limit": 4 * max(rounds, 1) + 16})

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
        "api_attempts": client.attempts if client else 0,
        "prompt_tokens": client.prompt_tokens if client else 0,
        "completion_tokens": client.completion_tokens if client else 0,
        "usage_unknown": client.usage_unknown if client else False,
        "runtime_s": round(perf_counter() - start, 3),
        "optimized_file": "optimized.v",
    }
    (run_dir / "report.json").write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    return result, run_dir
