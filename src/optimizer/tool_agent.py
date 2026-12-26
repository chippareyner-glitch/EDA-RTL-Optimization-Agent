"""Autonomous tool-calling LLM agent for RTL optimization.

Exposes our full deterministic EDA toolbox directly to the LLM via OpenAI-compatible
function calling:
  - inspect_design: RTLIL structural summary + baseline/best PPA + critical path
  - read_checkpoint: read RTL source of a saved checkpoint (guarded against huge dumps)
  - run_arith_pass: word-level RTLIL / egglog / prefix / cmp-sub transforms
  - run_gate_pass: X-safe Berkeley ABC or EPFL mockturtle (+ optional post-ABC) passes
  - run_cmp_sub_plan: custom per-stage native/sklansky/keep plan for cmp-sub chains
  - propose_egglog_rule: invent & formally SAT-prove a new algebraic rewrite rule
  - propose_verilog_rewrite: direct aggressive RTL rewrite (signature + PPA + 4-state SEC)
  - run_pareto_beam: launch parallel multi-seed Pareto Beam Search on selected checkpoints
  - verify_checkpoint: run strict 4-state FormalChecker + EquivalenceChecker
  - finish: stop and report summary

Every candidate is gated by strict Nangate45 STA (`area <= base && delay_ps <= base`)
and full 4-state formal + simulation equivalence before it can ever be accepted.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
from time import perf_counter

from src.optimizer import beam_search, mockturtle_opt
from src.optimizer.llm_client import DeepSeekClient, ModelUnavailable
from src.optimizer.local_rules import (
    RTLIL_ARITH_RULES,
    RTLIL_SYNTH_RULES,
    keep_other_configurations,
    source_candidates,
)
from src.optimizer.rule_dsl import RuleSpec, apply_rule_to_verilog, validate_rule_spec
from src.optimizer.rule_verifier import verify_rule_formal
from src.optimizer.rtlil_arith import ABC_DEEPSYN_RC, XSAFE_RECIPES, generate_rtlil_candidate
from src.optimizer.strategy_executor import execute_cmp_sub_plan
from src.optimizer.structure_analyzer import analyze_rtl_file
from src.tools.equiv_checker import EquivalenceChecker
from src.tools.formal_checker import FormalChecker
from src.tools.synth_evaluator import SynthEvaluator
from src.utils.verilog_helper import interface, top_name, uncomment
from src.workflow.state import improves, ppa_cost


AVAILABLE_ARITH_OPS = tuple(RTLIL_ARITH_RULES)
AVAILABLE_ABC_OPS = tuple(sorted(set(RTLIL_SYNTH_RULES) | set(XSAFE_RECIPES.keys())))
AVAILABLE_MT_OPS = tuple(sorted(mockturtle_opt.MOCKTURTLE_RECIPES))

SYSTEM_PROMPT = """You are an aggressive, rigorous RTL Hardware Optimization Agent targeting Nangate45 stdcell area (weight 0.5) and real Liberty delay_ps (weight 0.3), while minimizing API tokens (0.1) and runtime (0.1).

HARD CONSTRAINTS:
- Strict 4-state (0/1/x/z) equivalence is mandatory (`FormalChecker` + `EquivalenceChecker`).
- Both `area <= baseline.area` AND `delay_ps <= baseline.delay_ps` are required for acceptance.
- Keep module name, ports, widths, and parameter defaults identical.
- `synth.ys` re-runs `dc2; dretime; &dch -f; &nf; stime -p`, so gate sizing is overwritten — only structural topology, arithmetic microarchitecture, algebraic factoring/strength-reduction, MUX/control simplification, and FF/retiming changes survive!

STRATEGY:
1. Turn 1: call `inspect_design` and `read_checkpoint("c0")` together in one turn.
2. Focus turns on HIGH-LEVERAGE structural & algebraic moves (do NOT waste turns probing many single `run_gate_pass` recipes before `run_pareto_beam`!):
   - Algebraic / mul / add-sub / mux-const -> `run_arith_pass` (`egglog-eqsat`, `addsub-mux-share`, `cfz-deepsyn`) or invent & SAT-prove a new rule via `propose_egglog_rule`.
   - Compare-subtract chains -> `run_arith_pass` (`cmp-sub-*`, `sklansky-level-opt`, `kogge-stone-arith`, `brent-kung-arith`) or `run_cmp_sub_plan`.
   - Structural / algorithmic bottlenecks (barrel shifter, divider, rounding carry-in, sign-mag add/sub, accumulator, LIFO/FIFO pointers, FSM decode, fanout) -> BE BOLD with `propose_verilog_rewrite` (1-2 clean, concise rewrites per turn)! If `FORMAL_FAIL`/`SIM_FAIL`, read the counterexample and fix it.
3. Once you have 1-3 promising diverse checkpoints (e.g. `c0` plus your best verified rewrite or arithmetic checkpoint), invoke `run_pareto_beam(checkpoint_ids=[...])` — it runs all top ABC + mockturtle recipes in parallel and verifies equivalence automatically!
4. Keep reasoning crisp (a few short sentences). Verify your best candidate if unverified, then call `finish` before turns/tokens run out.
5. Note: older `verilog_code` tool arguments and `read_checkpoint` bodies are automatically compacted in history to save tokens; re-call `read_checkpoint(cid)` anytime you need to inspect a checkpoint again."""


TOOL_SCHEMAS = [
    {
        "type": "function",
        "function": {
            "name": "inspect_design",
            "description": "Analyze RTLIL structure, current best/baseline PPA, critical path stages, and all saved checkpoints.",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_checkpoint",
            "description": "Read Verilog source code of a checkpoint (e.g. 'c0' for baseline) so you can inspect or rewrite it.",
            "parameters": {
                "type": "object",
                "properties": {
                    "checkpoint_id": {"type": "string", "description": "Checkpoint ID such as 'c0'."},
                    "max_chars": {"type": "integer", "description": "Max characters to return (default 8000)."},
                },
                "required": ["checkpoint_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "run_arith_pass",
            "description": "Apply a word-level RTLIL/egglog/arithmetic transform to a checkpoint and measure Nangate45 PPA.",
            "parameters": {
                "type": "object",
                "properties": {
                    "checkpoint_id": {"type": "string"},
                    "op": {"type": "string", "enum": list(AVAILABLE_ARITH_OPS)},
                },
                "required": ["checkpoint_id", "op"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "run_gate_pass",
            "description": "Run a 4-state-safe gate-level optimization pass using Berkeley ABC or EPFL mockturtle (`mt-*`).",
            "parameters": {
                "type": "object",
                "properties": {
                    "checkpoint_id": {"type": "string"},
                    "engine": {"type": "string", "enum": ["abc", "mockturtle"]},
                    "recipe": {"type": "string", "description": "Recipe name (e.g. 'xsafe-sopb-dch', 'mt-sop-bal', 'mt-rw-dc')."},
                    "post_abc": {"type": "string", "description": "Optional ABC recipe after mockturtle (e.g. 'xsafe-sopb-dch')."},
                },
                "required": ["checkpoint_id", "engine", "recipe"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "run_cmp_sub_plan",
            "description": "Execute a custom per-stage native/sklansky/keep architecture plan for unsigned compare-subtract chains.",
            "parameters": {
                "type": "object",
                "properties": {
                    "checkpoint_id": {"type": "string"},
                    "per_stage": {
                        "type": "array",
                        "items": {"type": "string", "enum": ["native", "sklansky", "keep"]},
                    },
                    "default_arch": {"type": "string", "enum": ["native", "sklansky", "keep", "alt_even", "alt_odd"]},
                    "post_recipe": {"type": "string", "description": "Optional X-safe ABC recipe or 'none'."},
                },
                "required": ["checkpoint_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "propose_egglog_rule",
            "description": (
                "Propose a word-level algebraic rewrite rule using JSON AST nodes: "
                "{'var':'A'} (UPPERCASE), {'const':7}, or {'op':'add|sub|mul|and|or|xor|shl|shr|not|neg|mux','args':[...]}. "
                "The rule is formally SAT-proved across widths via Yosys before being applied to the checkpoint."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "checkpoint_id": {"type": "string"},
                    "name": {"type": "string", "description": "Lowercase snake_case rule name."},
                    "lhs": {"type": "object"},
                    "rhs": {"type": "object"},
                    "signed_modes": {
                        "type": "array",
                        "items": {"type": "boolean"},
                        "description": "Default [false, true]. Use [false] for unsigned-only rules.",
                    },
                },
                "required": ["checkpoint_id", "name", "lhs", "rhs"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "propose_verilog_rewrite",
            "description": (
                "Submit a complete rewritten Verilog module based on a checkpoint. "
                "Immediately checks interface, synthesizes on Nangate45, and runs strict 4-state formal + sim equivalence."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "checkpoint_id": {"type": "string"},
                    "rationale": {"type": "string", "description": "Short reason for this structural rewrite."},
                    "verilog_code": {"type": "string", "description": "Complete self-contained Verilog module code."},
                },
                "required": ["checkpoint_id", "rationale", "verilog_code"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "run_pareto_beam",
            "description": "Run fast parallel 2-layer Pareto Beam Search (ABC + optional mockturtle) on 1-4 chosen checkpoints.",
            "parameters": {
                "type": "object",
                "properties": {
                    "checkpoint_ids": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "1 to 4 checkpoint IDs to seed the beam search.",
                    },
                    "use_mockturtle": {"type": "boolean", "description": "Include EPFL mockturtle operators (default true)."},
                },
                "required": ["checkpoint_ids"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "verify_checkpoint",
            "description": "Run strict 4-state FormalChecker + EquivalenceChecker (if testbench provided) on a checkpoint.",
            "parameters": {
                "type": "object",
                "properties": {"checkpoint_id": {"type": "string"}},
                "required": ["checkpoint_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "finish",
            "description": "Finish optimization and report the final summary.",
            "parameters": {
                "type": "object",
                "properties": {
                    "best_checkpoint_id": {"type": "string"},
                    "summary": {"type": "string"},
                },
                "required": ["best_checkpoint_id", "summary"],
            },
        },
    },
]


def _extract_elab_module(code: str, top: str) -> str:
    mapped = f"{top}__mapped"
    m = re.search(rf"\bmodule\s+{re.escape(mapped)}\b.*?\bendmodule\b", code, re.S)
    if m:
        return re.sub(rf"(\bmodule\s+){re.escape(mapped)}\b", rf"\g<1>{top}", m.group(), count=1) + "\n"
    single = re.search(rf"\bmodule\s+{re.escape(top)}\b.*?\bendmodule\b", code, re.S)
    if single and "eda_gold_" not in single.group() and "eda_opt_" not in single.group():
        return single.group() + "\n"
    return code


def _clean_verilog_code(raw: str) -> str:
    text = raw.strip()
    m = re.search(r"```(?:systemverilog|verilog|sv|v)?\s*(.*?)```", text, re.S | re.I)
    if m:
        return m.group(1).strip() + "\n"
    return text + "\n"


def _fmt_metrics(m: dict, base: dict) -> dict:
    ba = float(base["area"])
    bd = float(base["delay_ps"]) if base.get("delay_ps") is not None else float(base["depth"])
    dval = float(m["delay_ps"]) if m.get("delay_ps") is not None else float(m["depth"])
    return {
        "area": round(float(m["area"]), 3),
        "area_delta_pct": round((float(m["area"]) - ba) / ba * 100.0, 2) if ba else 0.0,
        "delay_ps": round(float(m["delay_ps"]), 2) if m.get("delay_ps") is not None else None,
        "delay_delta_pct": round((dval - bd) / bd * 100.0, 2) if bd else 0.0,
        "depth": int(m["depth"]),
        "feasible": bool(float(m["area"]) <= ba + 1e-9 and dval <= bd + 1e-9),
        "ppa_cost": round(ppa_cost(m, base), 5),
    }


def _dval(m: dict) -> float:
    return float(m["delay_ps"]) if m.get("delay_ps") is not None else float(m["depth"])


def _compact_history(messages: list[dict], *, keep_latest_read: bool = True) -> None:
    """Shrink bulky older Verilog payloads in tool history while preserving `reasoning_content`.

    DeepSeek thinking mode requires `reasoning_content` to stay intact on assistant tool-call
    messages, so we only replace large repeated `verilog_code` arguments and stale
    `read_checkpoint` bodies with short checkpoint references.
    """
    read_indices = []
    for idx, msg in enumerate(messages):
        if msg.get("role") == "assistant" and msg.get("tool_calls"):
            new_tcs = []
            for tc in msg["tool_calls"]:
                fn = tc.get("function") or {}
                if fn.get("name") == "propose_verilog_rewrite":
                    raw_args = fn.get("arguments") or "{}"
                    try:
                        parsed = json.loads(raw_args) if isinstance(raw_args, str) else dict(raw_args)
                    except ValueError:
                        new_tcs.append(tc)
                        continue
                    vc = parsed.get("verilog_code")
                    if isinstance(vc, str) and len(vc) > 240:
                        parsed["verilog_code"] = f"<compacted {len(vc)} chars; see checkpoint result below>"
                        tc = dict(tc, function=dict(fn, arguments=json.dumps(parsed, ensure_ascii=False)))
                new_tcs.append(tc)
            msg["tool_calls"] = new_tcs
        elif msg.get("role") == "tool":
            raw = msg.get("content") or ""
            if '"verilog":' in raw and len(raw) > 500:
                read_indices.append(idx)

    drop_reads = read_indices[:-1] if (keep_latest_read and read_indices) else read_indices
    for idx in drop_reads:
        try:
            obj = json.loads(messages[idx]["content"])
        except ValueError:
            continue
        if isinstance(obj, dict) and "verilog" in obj:
            vlen = len(str(obj["verilog"]))
            obj["verilog"] = f"<omitted {vlen} chars to save tokens; re-call read_checkpoint('{obj.get('checkpoint_id', 'c0')}') if needed>"
            messages[idx]["content"] = json.dumps(obj, ensure_ascii=False)


def _compact_cp(cp: dict, base: dict) -> dict:
    return {
        "id": cp["id"],
        "label": cp["label"],
        "parent": cp["parent"],
        "verified": cp["verified"],
        "metrics": _fmt_metrics(cp["metrics"], base),
    }


def run_tool_agent_case(
    rtl_path: str | Path,
    out_dir: str | Path,
    *,
    top: str | None = None,
    tb_path: str | Path | None = None,
    max_turns: int = 12,
    token_limit: int = 64000,
    max_depth: int | None = None,
    beam_workers: int | None = None,
    use_mockturtle: bool = True,
    reasoning_effort: str = "low",
    max_output_tokens: int = 8192,
    preload_phase1_seeds: bool = True,
    client=None,
) -> tuple[dict, Path]:
    """Run the autonomous tool-calling RTL optimization agent on one design."""
    t0 = perf_counter()
    rtl_p = Path(rtl_path).resolve()
    tb_p = Path(tb_path).resolve() if tb_path else None
    out = Path(out_dir).resolve()
    out.mkdir(parents=True, exist_ok=True)
    source = rtl_p.read_text(encoding="utf-8-sig")
    top = top or top_name(source)
    spec = interface(source, top)

    gold_path = out / "gold.v"
    gold_path.write_text(source, encoding="utf-8")

    synth = SynthEvaluator()
    formal = FormalChecker(timeout=45)
    sim = EquivalenceChecker()

    def _measure(path_str: str | Path, work: Path) -> tuple[dict, dict]:
        work.mkdir(parents=True, exist_ok=True)
        m = synth.evaluate(Path(path_str), top, work)
        md = {"area": float(m.area), "depth": int(m.depth)}
        if m.delay_ps is not None:
            md["delay_ps"] = float(m.delay_ps)
        info = {}
        summary_file = work / "timing_summary.json"
        if summary_file.is_file():
            try:
                info = json.loads(summary_file.read_text(encoding="utf-8")) or {}
            except (OSError, ValueError):
                info = {}
        return md, info

    def _sec(path_str: str | Path) -> tuple[bool, str]:
        cand = Path(path_str)
        work = cand.parent / "sec"
        work.mkdir(parents=True, exist_ok=True)
        if tb_p is not None:
            s_ok, s_msg = sim.verify(gold_path, cand, top, tb_path=tb_p, work_dir=work / "sim")
            if not s_ok:
                return False, f"SIM_FAIL: {str(s_msg)[:280]}"
        f_ok, f_msg = formal.verify(gold_path, cand, top, work / "formal")
        if not f_ok:
            return False, f"FORMAL_FAIL: {str(f_msg)[:280]}"
        return True, "FORMAL+SIM_PROVED" if tb_p is not None else "FORMAL_PROVED"

    base_metrics, base_info = _measure(gold_path, out / "baseline_synth")

    checkpoints: dict[str, dict] = {
        "c0": {
            "id": "c0",
            "label": "baseline",
            "parent": None,
            "path": gold_path,
            "code": source,
            "elab": source,
            "metrics": base_metrics,
            "info": base_info,
            "verified": True,
            "verify_msg": "baseline identity",
            "sha": hashlib.sha256(source.encode()).hexdigest()[:12],
        }
    }
    best_id = "c0"
    cp_counter = 0
    seen_sha = {hashlib.sha256(uncomment(source).strip().encode()).digest()}

    def _new_cp(label: str, parent: str, code: str, work: Path, *, auto_verify: bool = False) -> dict:
        nonlocal cp_counter, best_id
        actual = interface(code, top)
        if actual.signature() != spec.signature():
            raise ValueError(f"Interface mismatch: expected {spec.signature()}, got {actual.signature()}")
        work.mkdir(parents=True, exist_ok=True)
        cp_path = work / "candidate.v"
        cp_path.write_text(code, encoding="utf-8")
        metrics, info = _measure(cp_path, work / "synth")
        cp_counter += 1
        cid = f"c{cp_counter}"
        verified = None
        verify_msg = "not verified yet"
        if auto_verify:
            verified, verify_msg = _sec(cp_path)
        cp = {
            "id": cid,
            "label": label,
            "parent": parent,
            "path": cp_path,
            "code": code,
            "elab": _extract_elab_module(code, top),
            "metrics": metrics,
            "info": info,
            "verified": verified,
            "verify_msg": verify_msg,
            "sha": hashlib.sha256(code.encode()).hexdigest()[:12],
        }
        checkpoints[cid] = cp
        seen_sha.add(hashlib.sha256(uncomment(code).strip().encode()).digest())
        if verified is True and improves(metrics, checkpoints[best_id]["metrics"], base_metrics, max_depth):
            best_id = cid
        return cp

    def _get_cp(cid: str) -> dict:
        if cid not in checkpoints:
            raise ValueError(f"Unknown checkpoint_id '{cid}'. Available: {sorted(checkpoints)}")
        return checkpoints[cid]

    # Cache structural summary once
    struct_summary = analyze_rtl_file(gold_path, top=top)
    action_log: list[dict] = []
    proved_rules: list[str] = []

    # Optional zero-token Phase 1 preload so the agent starts from strong deterministic source seeds.
    if preload_phase1_seeds:
        for p1_idx, (p1_label, p1_raw) in enumerate(source_candidates(source, top), start=1):
            try:
                p1_code = keep_other_configurations(source, p1_raw, top) if spec.parameters else p1_raw
                p1_sha = hashlib.sha256(uncomment(p1_code).strip().encode()).digest()
                if p1_sha in seen_sha:
                    continue
                p1_cp = _new_cp(f"phase1:{p1_label}", "c0", p1_code, out / f"preload_{p1_idx:02d}_{p1_label}", auto_verify=False)
                if improves(p1_cp["metrics"], checkpoints[best_id]["metrics"], base_metrics, max_depth):
                    ok_p1, msg_p1 = _sec(p1_cp["path"])
                    p1_cp["verified"] = ok_p1
                    p1_cp["verify_msg"] = msg_p1
                    if ok_p1:
                        best_id = p1_cp["id"]
            except (OSError, RuntimeError, ValueError):
                continue

    def _dispatch_tool(name: str, args: dict) -> tuple[dict, bool]:
        nonlocal best_id
        work_idx = len(action_log) + 1
        work = out / f"step_{work_idx:02d}_{name}"
        try:
            if name == "inspect_design":
                best_cp = checkpoints[best_id]
                cp_list = sorted(
                    checkpoints.values(),
                    key=lambda x: (x["verified"] is False, ppa_cost(x["metrics"], base_metrics)),
                )
                return {
                    "top": top,
                    "structure": struct_summary,
                    "baseline": _fmt_metrics(base_metrics, base_metrics),
                    "baseline_critical_path": {
                        "start": base_info.get("start_point"),
                        "end": base_info.get("end_point"),
                        "stages": (base_info.get("path_stages") or [])[:12],
                    },
                    "best_verified": _compact_cp(best_cp, base_metrics),
                    "checkpoints": [_compact_cp(c, base_metrics) for c in cp_list[:15]],
                    "available_tools": {
                        "arith_ops": list(AVAILABLE_ARITH_OPS),
                        "abc_ops": list(RTLIL_SYNTH_RULES),
                        "extra_abc_ops": sorted(set(AVAILABLE_ABC_OPS) - set(RTLIL_SYNTH_RULES)),
                        "mockturtle_ops": list(AVAILABLE_MT_OPS) if (use_mockturtle and mockturtle_opt.is_available()) else [],
                    },
                }, False

            if name == "read_checkpoint":
                cp = _get_cp(args["checkpoint_id"])
                max_c = max(500, min(16000, int(args.get("max_chars", 8000))))
                txt = cp["code"]
                truncated = len(txt) > max_c
                return {
                    "checkpoint_id": cp["id"],
                    "label": cp["label"],
                    "metrics": _fmt_metrics(cp["metrics"], base_metrics),
                    "truncated": truncated,
                    "verilog": txt[:max_c] + ("\n/* ...truncated... */" if truncated else ""),
                }, False

            if name == "run_arith_pass":
                cp = _get_cp(args["checkpoint_id"])
                op = args["op"]
                if op not in AVAILABLE_ARITH_OPS:
                    return {"error": f"Unknown arith op '{op}'"}, False
                code = generate_rtlil_candidate(cp["elab"], source, top, op, work / "gen")
                new_cp = _new_cp(f"{cp['id']}:{op}", cp["id"], code, work)
                beat_best = improves(new_cp["metrics"], checkpoints[best_id]["metrics"], base_metrics, max_depth)
                return {
                    "checkpoint": _compact_cp(new_cp, base_metrics),
                    "beats_best_verified": beat_best,
                    "critical_path_stages": (new_cp["info"].get("path_stages") or [])[:8],
                }, False

            if name == "run_gate_pass":
                cp = _get_cp(args["checkpoint_id"])
                engine = args["engine"]
                recipe = args["recipe"]
                post_abc = args.get("post_abc")
                if engine == "abc":
                    if recipe not in XSAFE_RECIPES:
                        return {"error": f"Unknown ABC recipe '{recipe}'. Examples: {list(RTLIL_SYNTH_RULES)}"}, False
                    code = generate_rtlil_candidate(cp["elab"], source, top, recipe, work / "gen")
                    lbl = f"{cp['id']}:{recipe}"
                elif engine == "mockturtle":
                    if not (use_mockturtle and mockturtle_opt.is_available()):
                        return {"error": "mockturtle (aigverse) is unavailable"}, False
                    if recipe not in mockturtle_opt.MOCKTURTLE_RECIPES:
                        return {"error": f"Unknown mockturtle recipe '{recipe}'. Available: {list(AVAILABLE_MT_OPS)}"}, False
                    post_cmd = XSAFE_RECIPES[post_abc] if post_abc else None
                    code = mockturtle_opt.generate_mockturtle_candidate(
                        cp["elab"], source, top, recipe, work / "gen",
                        post_abc_cmd=post_cmd, abc_rc_text=ABC_DEEPSYN_RC, timeout=25.0,
                    )
                    lbl = f"{cp['id']}:{recipe}" + (f"+{post_abc}" if post_abc else "")
                else:
                    return {"error": f"Unknown engine '{engine}'"}, False
                new_cp = _new_cp(lbl, cp["id"], code, work)
                return {
                    "checkpoint": _compact_cp(new_cp, base_metrics),
                    "beats_best_verified": improves(new_cp["metrics"], checkpoints[best_id]["metrics"], base_metrics, max_depth),
                    "critical_path_stages": (new_cp["info"].get("path_stages") or [])[:8],
                }, False

            if name == "run_cmp_sub_plan":
                cp = _get_cp(args["checkpoint_id"])
                plan = {
                    "name": f"agent_plan_{work_idx}",
                    "default_arch": args.get("default_arch", "native"),
                    "post_recipe": args.get("post_recipe", "none"),
                }
                if args.get("per_stage"):
                    plan["per_stage"] = list(args["per_stage"])
                code, _, _ = execute_cmp_sub_plan(cp["elab"], source, top, plan, work / "gen", min_stages=2)
                new_cp = _new_cp(f"{cp['id']}:cmp_plan_{work_idx}", cp["id"], code, work)
                return {
                    "checkpoint": _compact_cp(new_cp, base_metrics),
                    "beats_best_verified": improves(new_cp["metrics"], checkpoints[best_id]["metrics"], base_metrics, max_depth),
                }, False

            if name == "propose_egglog_rule":
                cp = _get_cp(args["checkpoint_id"])
                rname = str(args["name"]).strip()
                s_modes = tuple(bool(x) for x in (args.get("signed_modes") or [False, True]))
                spec_rule = RuleSpec(name=rname, lhs=args["lhs"], rhs=args["rhs"], signed_modes=s_modes, source="llm-tool-agent")
                validate_rule_spec(spec_rule)
                status, reason, matrix = verify_rule_formal(spec_rule, work_dir=work / "rule_sat", timeout=25)
                if status != "verified":
                    return {"status": status, "reason": reason, "matrix": matrix}, False
                proved_rules.append(rname)
                rewritten, changed = apply_rule_to_verilog(cp["code"], spec_rule)
                if not changed:
                    return {
                        "status": "verified_but_no_match",
                        "rule_name": rname,
                        "matrix": matrix,
                        "note": "Rule is mathematically proved, but did not match any simple assign RHS in this checkpoint.",
                    }, False
                wrapped = keep_other_configurations(source, rewritten, top) if spec.parameters else rewritten
                new_cp = _new_cp(f"{cp['id']}:rule_{rname}", cp["id"], wrapped, work, auto_verify=True)
                return {
                    "status": "verified_and_applied",
                    "rule_name": rname,
                    "matrix": matrix,
                    "checkpoint": _compact_cp(new_cp, base_metrics),
                    "verify_msg": new_cp["verify_msg"],
                }, False

            if name == "propose_verilog_rewrite":
                cp = _get_cp(args["checkpoint_id"])
                raw_code = _clean_verilog_code(args["verilog_code"])
                rationale = str(args.get("rationale", ""))[:160]
                new_cp = _new_cp(f"{cp['id']}:llm_rw_{work_idx}", cp["id"], raw_code, work, auto_verify=True)
                return {
                    "rationale": rationale,
                    "checkpoint": _compact_cp(new_cp, base_metrics),
                    "verified": new_cp["verified"],
                    "verify_msg": new_cp["verify_msg"],
                    "beats_best_verified": new_cp["verified"] is True and improves(new_cp["metrics"], checkpoints[best_id]["metrics"], base_metrics, max_depth),
                    "critical_path_stages": (new_cp["info"].get("path_stages") or [])[:8],
                }, False

            if name == "run_pareto_beam":
                cids = list(dict.fromkeys(args.get("checkpoint_ids") or []))[:4]
                if not cids:
                    return {"error": "Provide 1-4 checkpoint_ids"}, False
                seeds = []
                for cid in cids:
                    cp = _get_cp(cid)
                    seeds.append({"label": cp["id"], "elab": cp["elab"]})
                inc_m = checkpoints[best_id]["metrics"]
                # Pass a slightly loose incumbent if best_id is still baseline so beam returns top verified candidate.
                winner, records = beam_search.run_pareto_beam(
                    seeds,
                    source,
                    top,
                    spec,
                    base_metrics,
                    inc_m,
                    work,
                    measure_fn=_measure,
                    sec_fn=_sec,
                    max_depth=max_depth,
                    workers=beam_workers,
                    use_mockturtle=bool(args.get("use_mockturtle", True)) and use_mockturtle,
                )
                if winner is not None:
                    win_code = winner["path"].read_text(encoding="utf-8")
                    cp_counter_cp = _new_cp(f"beam:{winner['chain']}", cids[0], win_code, work / "winner", auto_verify=False)
                    cp_counter_cp["verified"] = True
                    cp_counter_cp["verify_msg"] = "verified by beam_search"
                    if improves(cp_counter_cp["metrics"], checkpoints[best_id]["metrics"], base_metrics, max_depth):
                        best_id = cp_counter_cp["id"]
                    return {
                        "status": "improved",
                        "winner": _compact_cp(cp_counter_cp, base_metrics),
                        "chain": winner["chain"],
                        "checked": len(records),
                    }, False
                return {
                    "status": "no_improvement",
                    "checked": len(records),
                    "note": records[0]["message"] if records else "No beam candidate beat incumbent",
                }, False

            if name == "verify_checkpoint":
                cp = _get_cp(args["checkpoint_id"])
                if cp["verified"] is None:
                    ok, msg = _sec(cp["path"])
                    cp["verified"] = ok
                    cp["verify_msg"] = msg
                    if ok and improves(cp["metrics"], checkpoints[best_id]["metrics"], base_metrics, max_depth):
                        best_id = cp["id"]
                return {
                    "checkpoint": _compact_cp(cp, base_metrics),
                    "verify_msg": cp["verify_msg"],
                    "best_verified_id": best_id,
                }, False

            if name == "finish":
                req_id = args.get("best_checkpoint_id")
                if req_id in checkpoints and checkpoints[req_id]["verified"] is None:
                    ok, msg = _sec(checkpoints[req_id]["path"])
                    checkpoints[req_id]["verified"] = ok
                    checkpoints[req_id]["verify_msg"] = msg
                    if ok and improves(checkpoints[req_id]["metrics"], checkpoints[best_id]["metrics"], base_metrics, max_depth):
                        best_id = req_id
                return {
                    "status": "finished",
                    "best_verified": _compact_cp(checkpoints[best_id], base_metrics),
                    "agent_summary": str(args.get("summary", ""))[:400],
                }, True

            return {"error": f"Unknown tool '{name}'"}, False
        except Exception as exc:
            return {"error": f"{type(exc).__name__}: {str(exc)[:300]}"}, False

    # Build LLM client and run autonomous tool loop
    agent_status = "completed"
    final_summary = ""
    if client is None:
        client = DeepSeekClient(token_limit=token_limit)

    preloaded_note = ""
    if len(checkpoints) > 1:
        preloaded_summary = ", ".join(
            f"{cid}={cp['label']}(v={cp['verified']},A={cp['metrics']['area']:.1f},D={cp['metrics'].get('delay_ps')})"
            for cid, cp in list(checkpoints.items())[1:5]
        )
        preloaded_note = f" Preloaded Phase 1 seeds: {preloaded_summary}."
    user_init = (
        f"Optimize module `{top}` (baseline: {json.dumps(_fmt_metrics(base_metrics, base_metrics))})."
        f"{preloaded_note} "
        f"You have up to {max_turns} turns and {token_limit} tokens. "
        "Inspect the design first, make decisive high-leverage optimizations (tools + bold structural rewrites where warranted), "
        "polish with `run_pareto_beam`, verify your winner, and call `finish`."
    )
    messages: list[dict] = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_init},
    ]

    done = False
    turns_used = 0
    trunc_retries = 0
    for turn in range(1, max_turns + 1):
        turns_used = turn
        try:
            msg = client.chat_with_tools(
                messages,
                TOOL_SCHEMAS,
                tool_choice="auto",
                max_tokens_override=max_output_tokens,
                reasoning_effort=reasoning_effort,
            )
        except ModelUnavailable as exc:
            agent_status = f"stopped: {exc}"
            break
        except ValueError as exc:
            if "finish_reason=length" in str(exc) and trunc_retries < 2:
                trunc_retries += 1
                messages.append({
                    "role": "user",
                    "content": "Your previous response hit the token limit. Keep thinking very brief and immediately emit concrete tool call(s) (or `finish`).",
                })
                continue
            agent_status = f"stopped: {exc}"
            break

        tool_calls = msg.get("tool_calls") or []
        assistant_entry = {"role": "assistant", "content": msg.get("content") or ""}
        if msg.get("reasoning_content") is not None:
            assistant_entry["reasoning_content"] = msg["reasoning_content"]
        if tool_calls:
            assistant_entry["tool_calls"] = tool_calls
        messages.append(assistant_entry)

        if not tool_calls:
            final_summary = str(msg.get("content") or "")[:400]
            if turn >= 2:
                break
            messages.append({
                "role": "user",
                "content": "Please invoke a tool (e.g. `inspect_design` or `finish`).",
            })
            continue

        turns_left = max_turns - turn
        tokens_left_est = max(
            0,
            token_limit - int(getattr(client, "prompt_tokens", 0)) - int(getattr(client, "completion_tokens", 0)),
        )
        for tc_idx, tc in enumerate(tool_calls):
            tc_id = tc.get("id", "call_0")
            fn = tc.get("function", {})
            fn_name = fn.get("name", "")
            raw_args = fn.get("arguments") or "{}"
            try:
                parsed_args = json.loads(raw_args) if isinstance(raw_args, str) else dict(raw_args)
            except ValueError:
                parsed_args = {}
            result_obj, is_done = _dispatch_tool(fn_name, parsed_args)
            action_log.append({
                "turn": turn,
                "tool": fn_name,
                "args": {k: (f"<{len(v)} chars>" if k == "verilog_code" and isinstance(v, str) else v) for k, v in parsed_args.items()},
                "result": result_obj,
            })
            # Attach compact budget status to the final tool result of each turn.
            msg_payload = dict(result_obj) if isinstance(result_obj, dict) else {"result": result_obj}
            if tc_idx == len(tool_calls) - 1 and not is_done:
                msg_payload["budget"] = {
                    "turns_left": turns_left,
                    "tokens_left": tokens_left_est,
                    "best_verified": best_id,
                }
                if turns_left <= 2 or tokens_left_est < 18000:
                    msg_payload["budget"]["hint"] = (
                        "Wrap up now: call run_pareto_beam on your top 1-3 diverse checkpoints (if not yet run), then call finish."
                    )
            messages.append({
                "role": "tool",
                "tool_call_id": tc_id,
                "content": json.dumps(msg_payload, ensure_ascii=False),
            })
            if is_done:
                final_summary = result_obj.get("agent_summary", "")
                done = True
        # Compact older verbose Verilog payloads so context stays lean across turns.
        _compact_history(messages, keep_latest_read=True)
        if done:
            break

    # Safety net: verify any unverified top-3 feasible candidates before exiting!
    unverified_promising = sorted(
        [
            cp for cp in checkpoints.values()
            if cp["verified"] is None and improves(cp["metrics"], checkpoints[best_id]["metrics"], base_metrics, max_depth)
        ],
        key=lambda x: ppa_cost(x["metrics"], base_metrics),
    )[:3]
    for cp in unverified_promising:
        ok, msg = _sec(cp["path"])
        cp["verified"] = ok
        cp["verify_msg"] = msg
        if ok and improves(cp["metrics"], checkpoints[best_id]["metrics"], base_metrics, max_depth):
            best_id = cp["id"]

    best_cp = checkpoints[best_id]
    opt_dest = out / "optimized.v"
    opt_dest.write_bytes(best_cp["path"].read_bytes())

    base_a, final_a = float(base_metrics["area"]), float(best_cp["metrics"]["area"])
    base_d, final_d = _dval(base_metrics), _dval(best_cp["metrics"])
    improved = (best_id != "c0") and improves(best_cp["metrics"], base_metrics, base_metrics, max_depth)
    report = {
        "top": top,
        "mode": "tool-agent",
        "model": getattr(client, "active_model", "unknown"),
        "status": agent_status,
        "summary": final_summary,
        "turns_used": turns_used,
        "tool_calls": len(action_log),
        "proved_rules": proved_rules,
        "baseline": base_metrics,
        "final": best_cp["metrics"],
        "winner_id": best_id,
        "winner_label": best_cp["label"],
        "selection": "verified_candidate" if improved else "baseline_fallback",
        "delta_area_pct": round((final_a - base_a) / base_a * 100.0, 2) if base_a else 0.0,
        "delta_delay_pct": round((final_d - base_d) / base_d * 100.0, 2) if base_d else 0.0,
        "prompt_tokens": int(getattr(client, "prompt_tokens", 0)),
        "completion_tokens": int(getattr(client, "completion_tokens", 0)),
        "api_attempts": int(getattr(client, "attempts", 0)),
        "runtime_s": round(perf_counter() - t0, 3),
        "actions": action_log,
        "optimized_path": str(opt_dest),
    }
    (out / "report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    return report, out
