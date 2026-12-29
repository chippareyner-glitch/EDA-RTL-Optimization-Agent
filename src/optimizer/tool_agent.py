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
from src.optimizer.accum_opt import _parse_accum, generate_accum_candidate
from src.optimizer.carry_borrow import generate_carry_borrow_candidate
from src.optimizer.comb_div_opt import _parse_comb_div, generate_comb_div_candidate
from src.optimizer.experience import ExperienceStore, Skill, fingerprint, structural_features
from src.optimizer.llm_client import DeepSeekClient, ModelUnavailable
from src.optimizer.reflector import classify_failure
from src.optimizer.local_rules import (
    RTLIL_ARITH_RULES,
    RTLIL_SYNTH_RULES,
    keep_other_configurations,
    source_candidates,
)
from src.optimizer.pipe_adder import _parse_pipeline_adder, generate_pipe_adder_candidate
from src.optimizer.playbook import PLANNER_METHOD_PROMPT, format_playbook_for_prompt, match_playbook_hints
from src.optimizer.radix_div_opt import _parse_radix_div, generate_radix_div_candidate, verify_radix_div_equivalence
from src.optimizer.round_opt import _parse_round, generate_round_candidate
from src.optimizer.rule_dsl import RuleSpec, apply_rule_to_verilog, validate_rule_spec
from src.optimizer.rule_verifier import verify_rule_formal
from src.optimizer.rtlil_arith import ABC_DEEPSYN_RC, XSAFE_RECIPES, generate_rtlil_candidate
from src.optimizer.stack_opt import _parse_stack, generate_stack_candidate, verify_stack_equivalence
from src.optimizer.strategy_executor import execute_cmp_sub_plan
from src.optimizer.structure_analyzer import analyze_rtl_file
from src.tools.equiv_checker import EquivalenceChecker
from src.tools.formal_checker import FormalChecker
from src.tools.sta_evaluator import NativeStaEvaluator
from src.tools.synth_evaluator import SynthEvaluator
from src.utils.verilog_helper import interface, top_name, uncomment
from src.workflow.state import improves, ppa_cost, weighted_gain_pp


AVAILABLE_ARITH_OPS = tuple(RTLIL_ARITH_RULES)
AVAILABLE_ABC_OPS = tuple(sorted(set(RTLIL_SYNTH_RULES) | set(XSAFE_RECIPES.keys())))
AVAILABLE_MT_OPS = tuple(sorted(mockturtle_opt.MOCKTURTLE_RECIPES))

def _build_system_prompt(evaluator: str, selection_mode: str, active_tools: set[str] | None = None) -> str:
    if evaluator == "sta072":
        eval_desc = (
            "DUAL-FLOW NATIVE YOSYS 0.72+ STA (`synth`+`generic` avg; X1 `cell33`, incl. FFs; plain `abc -liberty`, NO `dc2;&dch`). "
            "Source arithmetic/carry-skip/register structure dominates!"
        )
    else:
        eval_desc = (
            "Yosys 0.33 + ABC `stime -p` (`dc2; dretime; &dch -f; &nf`, incl. FFs). "
            "Only structural topology, arithmetic, factoring, MUX simplification, and FF/retiming survive."
        )
    accept_rule = (
        "- Objective: maximize `weighted_gain_pp = 50*(1 - A/A0) + 30*(1 - T/T0)` (single-metric trade-off allowed if pp higher)."
        if selection_mode == "weighted"
        else "- Require BOTH `area <= baseline.area` AND `delay_ps <= baseline.delay_ps`."
    )
    tool_tips = []
    at = active_tools
    if at is None or "run_carry_borrow_plan" in at:
        tool_tips.append("- `run_carry_borrow_plan`: compare `carry_borrow` vs `parallel_borrow` (ABC tip g=5,f=4,p=5; STA tip g=4,f=2,p=15).")
    if at is None or "run_pipe_adder_plan" in at:
        tool_tips.append("- `run_pipe_adder_plan`: `free_shift=true, sub_chunks=2, fixup='xor', pipe_prop=true`, compare `carry_tree='kogge_keep'/'block_skip'/'kogge_stone'`.")
    if at is None or "run_round_plan" in at:
        tool_tips.append("- `run_round_plan`: `tie_split=true`, tune `skip_taps`/`shared_lo`/`aoi_lo`/`aoi_hi`.")
    if at is None or "run_comb_div_plan" in at:
        tool_tips.append("- `run_comb_div_plan`: tune `split` (4..7) & `keep_take` (STA vs ABC winners differ!).")
    if at is None or "run_radix_div_plan" in at:
        tool_tips.append("- `run_radix_div_plan`: tune `sub_split`/`neg_split`/`keep_ctrl` (auto inductive proof).")
    if at is None or "run_accum_plan" in at:
        tool_tips.append("- `run_accum_plan`: tune `ungated_p`, `skip_group` (0/2/3), `neg_g_mask`, `absorb_gp` (big STA win!).")
    if at is None or "run_stack_plan" in at:
        tool_tips.append("- `run_stack_plan`: tune `inv_mask` & `drop_pop_clear` (auto inductive proof).")
    if at is None or "run_cmp_sub_plan" in at:
        tool_tips.append("- `run_cmp_sub_plan`: per-stage native/sklansky/keep compare-subtract plan.")
    tips_block = ("\n" + "\n".join(tool_tips)) if tool_tips else ""
    return (
        "You are an aggressive, rigorous RTL Optimization Agent for Nangate45 area (0.5) & delay_ps (0.3), minimizing tokens (0.1) & runtime (0.1).\n"
        f"- Strict 4-state (0/1/x/z) equivalence mandatory. Keep module/ports/widths/parameter defaults.\n{accept_rule}\n"
        f"- Evaluator: {eval_desc}\n\n"
        "STRATEGY:\n"
        "1. Turn 1: call `inspect_design` (add `read_checkpoint('c0')` only if you plan to hand-rewrite RTL). Do NOT re-read unchanged checkpoints.\n"
        "2. Spend turns on high-leverage structural/algebraic moves (no blind single-recipe spam before beam!):"
        f"{tips_block}\n"
        "- General RTL: check `applicable_arith_hint` before `run_arith_pass`; use `propose_egglog_rule` (SAT-proved algebraic rewrites) "
        "and bold `propose_verilog_rewrite` (with concise `hypothesis` & `guard`) when no specialized tool applies!\n"
        "3. ALWAYS pass 2-4 structurally distinct seeds (NOT just `c0`) into `run_pareto_beam`, because arithmetic transforms often look worse pre-mapping.\n"
        "4. Keep reasoning ultra-crisp (<=3 short sentences). Avoid duplicate tool calls. Leave budget to call `run_pareto_beam` then `finish`.\n\n"
        + PLANNER_METHOD_PROMPT
    )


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
            "name": "run_carry_borrow_plan",
            "description": (
                "Generate and measure a structurally verified conditional unsigned magnitude add/sub candidate "
                "from the original RTLIL graph. Lets you trade off `carry_borrow` (shared propagate + carry-skip + "
                "alternating a/~b comparator) vs `parallel_borrow` (widened diff borrow reuse), plus tune "
                "skip geometry and comparator polarity for the current mapper and bit width."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "checkpoint_id": {"type": "string", "description": "Reference checkpoint ID (recognizes against original RTL)."},
                    "mode": {
                        "type": "string",
                        "enum": ["carry_borrow", "parallel_borrow"],
                        "description": "'carry_borrow' shares carry/borrow (smaller area, tunable delay); 'parallel_borrow' runs widened sub+add in parallel (often faster on shorter widths).",
                    },
                    "group": {"type": "integer", "description": "Carry-skip group size [2..12] (ABC tip: 5, STA tip: 4)."},
                    "first": {"type": "integer", "description": "First skip boundary [1..12] (ABC tip: 4, STA tip: 2)."},
                    "high": {"type": "integer", "description": "Max high comparison chain width [2..32] (default 16)."},
                    "polarity": {"type": "integer", "description": "4-bit mask [0..15] choosing a[i] (1) vs ~b[i] (0) every 4 bits (ABC tip: 5, STA tip: 15)."},
                    "use_x": {"type": "boolean", "description": "Use raw xor `cb_x` instead of `cb_p` in comparator (default false)."},
                    "keep_pass": {"type": "boolean", "description": "Keep `(* keep *)` on skip bypass signals (default true)."},
                    "start_at_first": {"type": "boolean", "description": "Begin skip bypass at bit `first` inclusive (default false)."},
                    "mux_sign": {"type": "boolean", "description": "Emit `(* keep *)` MUX2 sign select instead of AND-OR (default false)."},
                    "polarity_mask": {"type": "integer", "description": "Optional full per-bit A/~B comparator mask."},
                    "post_recipe": {"type": "string", "description": "Optional X-safe ABC recipe (e.g. 'xsafe-sopb-dch', 'xsafe-simple-bal') or 'none'."},
                },
                "required": ["checkpoint_id", "mode"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "run_pipe_adder_plan",
            "description": (
                "Rewrite a multi-stage pipelined ripple adder into parallel chunk partial sums with pipelined "
                "carry/propagate flags and configurable carry fixup (preserving exact latency, valid/bubbles, "
                "reset, and non-default parameter overrides)."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "checkpoint_id": {"type": "string", "description": "Reference checkpoint ID (recognizes against original RTL)."},
                    "sub_chunks": {"type": "integer", "enum": [1, 2, 4], "description": "Sub-chunks per original stage (e.g. 2 turns 4x16 into 8x8)."},
                    "fixup": {"type": "string", "enum": ["xor", "add"], "description": "'xor' uses logarithmic prefix-AND XOR increment; 'add' uses +ci."},
                    "pipe_prop": {"type": "boolean", "description": "Pipeline precomputed chunk propagate flags (faster, slightly more FFs)."},
                    "use_xor_co": {"type": "boolean", "description": "Use g ^ (p & ci) instead of g | (p & ci) (exact; default false)."},
                    "defer_stage0": {"type": "boolean", "description": "Defer stage-0 intra-chunk sum fixup to stage 1 (cuts stage-0 delay strongly when sub_chunks>1)."},
                    "free_shift": {"type": "boolean", "description": "Use reset-free DFF_X1 chunk shift pipeline with gated final result_q (saves huge area & delay!)."},
                    "skip_group": {"type": "integer", "description": "Intra-chunk carry-skip group size (0=native add, 3=grouped lookahead; used with free_shift=true)."},
                    "skip_at": {"type": "integer", "description": "Single intra-chunk carry-skip tap bit index (e.g. 6 for 8-bit chunks; -1 uses periodic taps)."},
                    "mux_carry": {"type": "boolean", "description": "Use 2:1 MUX carry recurrence inside skip group (`p ? c : y` / `pg ? carry[L] : gg`)."},
                    "use_g_mask": {"type": "integer", "description": "Bitmask choosing `g | (p & c)` vs `p ? c : x` for non-skip bits (e.g. 110 = 0x6e)."},
                    "factor_fixup_at": {"type": "integer", "description": "Factor `(&r2[fa-1:0]) & c2` out of upper XOR fixup bits (e.g. 3; 0=off)."},
                    "carry_tree": {"type": "string", "enum": ["block_skip", "kogge_keep", "kogge_stone"], "description": "Inter-chunk carry network ('block_skip' is fastest/smallest on native STA; 'kogge_stone' is great on ABC)."},
                },
                "required": ["checkpoint_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "run_round_plan",
            "description": (
                "Rewrite an IEEE-style combinational rounding incrementer with bit-0 tie-split, tunable "
                "carry-skip prefix taps (`skip_taps`), optional shared prefix AND, and AOI/OAI sum bits, "
                "preserving exact `'x'` propagation on illegal modes and non-default parameter overrides."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "checkpoint_id": {"type": "string"},
                    "tie_split": {"type": "boolean", "description": "Decouple y[0] tie logic from bit-1 carry (default true)."},
                    "skip_taps": {"type": "array", "items": {"type": "integer"}, "description": "Prefix skip tap indices (e.g. [8, 15] for 24b)."},
                    "shared_lo": {"type": "integer", "description": "Shared low-prefix AND upper bit (e.g. 5)."},
                    "aoi_lo": {"type": "integer", "description": "Start bit for `(x|c)&~c_next` AOI form (-1=off, e.g. 13)."},
                    "aoi_hi": {"type": "integer", "description": "End bit for AOI form (-1=off, e.g. 15)."},
                },
                "required": ["checkpoint_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "run_comb_div_plan",
            "description": (
                "Rewrite a combinational unsigned restoring divider to share `bn = ~B`, reuse subtracter "
                "`delta` as carry-MUX select, and split strict unsigned compare into low ripple + high lookahead."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "checkpoint_id": {"type": "string"},
                    "split": {"type": "integer", "description": "Low/high comparator split bit [1..W_B-1] (e.g. 4, 5, 6)."},
                    "keep_take": {"type": "boolean", "description": "Keep `(* keep *)` on stage quotient/take wire (default true)."},
                    "post_recipe": {"type": "string", "description": "Optional X-safe ABC recipe (e.g. 'xsafe-simple-bal') or 'none'."},
                },
                "required": ["checkpoint_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "run_radix_div_plan",
            "description": (
                "Rewrite a sequential radix-2 signed/unsigned divider to replace saved operand buses with "
                "2 sign FFs, drop redundant NEG_DIVISOR MSB, eliminate `start_cnt` FF, compact conditional "
                "negate, and split mutually exclusive cycle enables. Auto-verified via inductive state-relation proof!"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "checkpoint_id": {"type": "string"},
                    "sub_split": {"type": "integer", "description": "Subtracter low/high carry-lookahead split bit (default 3)."},
                    "neg_split": {"type": "integer", "description": "Conditional negator OR-prefix split bit (default 3)."},
                    "keep_ctrl": {"type": "boolean", "description": "Keep `(* keep *)` on split control/carry signals (default true)."},
                },
                "required": ["checkpoint_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "run_accum_plan",
            "description": (
                "Rewrite a 4-beat gated unsigned accumulator into compact 3-bit phase state encoding, removing "
                "dead duplicate accumulator registers, with tunable carry-skip and polarity knobs."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "checkpoint_id": {"type": "string"},
                    "ungated_p": {"type": "boolean", "description": "Use ungated raw inputs for carry propagate (sound when nonzero carry implies enabled operands)."},
                    "skip_group": {"type": "integer", "enum": [0, 2, 3, 4], "description": "Carry-skip group size (0=ripple, 3=grouped lookahead)."},
                    "neg_g_mask": {"type": "integer", "description": "Bitmask inverting per-bit generate polarity (~g vs g), e.g. 33 (0x21), 0, or 255."},
                    "half_sum_xor": {"type": "boolean", "description": "Use explicit `p ^ g` half-sum (default true)."},
                    "absorb_gp": {"type": "boolean", "description": "Use `p & (g | c)` absorption identity (cuts area & STA delay; default false)."},
                },
                "required": ["checkpoint_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "run_stack_plan",
            "description": (
                "Rewrite a shallow power-of-2 pointer-based LIFO stack into thermometer/occupancy encoding with "
                "tunable inverted slot storage polarity (`inv_mask`) and optional unobservable pop-clear elision. "
                "Verified by sound protocol-free inductive state-relation proof + 5-step clock BMC."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "checkpoint_id": {"type": "string"},
                    "inv_mask": {"type": "integer", "description": "Slot polarity bitmask (e.g. 11=0b1011, 0, or 15=0b1111 for depth 4)."},
                    "drop_pop_clear": {"type": "boolean", "description": "Omit unobservable non-reset slot clears (default true)."},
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
                    "hypothesis": {"type": "string", "description": "Optional structural hypothesis (what bottleneck is changed)."},
                    "guard": {"type": "string", "description": "Optional equivalence precondition and falsifying edge case to check."},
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
        if "__eda_opt" in single.group() and "__eda_gold" in single.group():
            return code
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
    both_ok = bool(float(m["area"]) <= ba + 1e-9 and dval <= bd + 1e-9)
    return {
        "area": round(float(m["area"]), 3),
        "area_delta_pct": round((float(m["area"]) - ba) / ba * 100.0, 2) if ba else 0.0,
        "delay_ps": round(float(m["delay_ps"]), 2) if m.get("delay_ps") is not None else None,
        "delay_delta_pct": round((dval - bd) / bd * 100.0, 2) if bd else 0.0,
        "depth": int(m["depth"]),
        "feasible": both_ok,
        "both_smaller": both_ok,
        "weighted_gain_pp": round(weighted_gain_pp(m, base), 3),
        "ppa_cost": round(ppa_cost(m, base), 5),
    }


def _dval(m: dict) -> float:
    return float(m["delay_ps"]) if m.get("delay_ps") is not None else float(m["depth"])


_CORE_TOOLS = frozenset({
    "inspect_design",
    "read_checkpoint",
    "run_arith_pass",
    "run_gate_pass",
    "propose_egglog_rule",
    "propose_verilog_rewrite",
    "run_pareto_beam",
    "verify_checkpoint",
    "finish",
})


def _select_tool_schemas(source: str, top: str, playbook_hints: list[dict]) -> list[dict]:
    """Attach specialized `run_*_plan` schemas only when their parser/cue matches `source`."""
    hint_ids = {h["id"] for h in playbook_hints}
    allowed = set(_CORE_TOOLS)
    if "sign_mag_carry_borrow" in hint_ids:
        allowed.add("run_carry_borrow_plan")
    if "cmp_sub_chain_divider" in hint_ids:
        allowed.add("run_cmp_sub_plan")
    for tool_name, parser_fn in (
        ("run_round_plan", _parse_round),
        ("run_comb_div_plan", _parse_comb_div),
        ("run_radix_div_plan", _parse_radix_div),
        ("run_accum_plan", _parse_accum),
        ("run_stack_plan", _parse_stack),
        ("run_pipe_adder_plan", _parse_pipeline_adder),
    ):
        try:
            parser_fn(source, top)
            allowed.add(tool_name)
        except (ValueError, KeyError, TypeError):
            pass
    selected = []
    for schema in TOOL_SCHEMAS:
        fn = schema["function"]
        if fn["name"] not in allowed:
            continue
        # Return shallow compacted description copies to save prompt tokens every turn.
        slim_params = json.loads(json.dumps(fn["parameters"]))
        for pdef in (slim_params.get("properties") or {}).values():
            if isinstance(pdef, dict) and isinstance(pdef.get("description"), str) and len(pdef["description"]) > 88:
                pdef["description"] = pdef["description"][:85].rstrip() + "..."
        desc = fn["description"]
        if len(desc) > 130:
            desc = desc[:127].rstrip() + "..."
        selected.append({"type": "function", "function": {"name": fn["name"], "description": desc, "parameters": slim_params}})
    return selected


def _applicable_arith_hint(struct_summary: dict, playbook_hints: list[dict]) -> list[str]:
    """Return likely-applicable `run_arith_pass` op hints so the model avoids blind misses."""
    opps = {o.get("kind") for o in (struct_summary.get("opportunities") or [])}
    cells = struct_summary.get("top_cell_types") or {}
    hids = {h["id"] for h in playbook_hints}
    out = []
    if "logical_rshift_decode" in hids:
        out.append("shared-shift-decode")
    if "sign_mag_carry_borrow" in hids:
        out.extend(["share-carry-borrow", "share-borrow-compare"])
    if "late_cin_rounding" in hids:
        out.extend(["speculative-late-inc", "late-cin-prefix-inc"])
    if "cmp_sub_chain_divider" in hids or "cmp_sub_chain" in opps:
        out.extend(["cmp-sub-alt-odd", "cmp-sub-all-native", "sklansky-level-opt"])
    if "$mul" in cells or ({"mux_mul_bank", "partial_product_tree"} & opps):
        out.extend(["native-multiplier", "mux-mul-share", "egglog-eqsat"])
    if "$add" in cells and "$sub" in cells and "$mux" in cells:
        out.append("addsub-mux-share")
    if not out and not struct_summary.get("sequential"):
        out.extend(["cfz-deepsyn"])
    return list(dict.fromkeys(out))


def _compact_history(messages: list[dict], *, keep_latest_read: bool = True) -> None:
    """Shrink stale verbose tool payloads while preserving DeepSeek `reasoning_content`."""
    read_indices = []
    inspect_indices = []
    tool_indices = []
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
                        parsed["verilog_code"] = f"<compacted {len(vc)} chars>"
                        tc = dict(tc, function=dict(fn, arguments=json.dumps(parsed, ensure_ascii=False)))
                new_tcs.append(tc)
            msg["tool_calls"] = new_tcs
        elif msg.get("role") == "tool":
            raw = msg.get("content") or ""
            tool_indices.append(idx)
            if '"verilog":' in raw and len(raw) > 500:
                read_indices.append(idx)
            if '"available_tools":' in raw or '"baseline_critical_path":' in raw:
                inspect_indices.append(idx)

    drop_reads = read_indices[:-1] if (keep_latest_read and read_indices) else read_indices
    for idx in drop_reads:
        try:
            obj = json.loads(messages[idx]["content"])
        except ValueError:
            continue
        if isinstance(obj, dict) and "verilog" in obj:
            vlen = len(str(obj["verilog"]))
            obj["verilog"] = f"<omitted {vlen} chars ({obj.get('checkpoint_id', 'c0')})>"
            messages[idx]["content"] = json.dumps(obj, ensure_ascii=False)

    # Compact stale inspect_design payloads and bulky old tool outputs (keep latest 3 raw).
    for idx in inspect_indices[:-1] if len(inspect_indices) > 1 else []:
        try:
            obj = json.loads(messages[idx]["content"])
        except ValueError:
            continue
        if isinstance(obj, dict):
            obj.pop("available_tools", None)
            obj.pop("baseline_critical_path", None)
            obj.pop("structure", None)
            if "checkpoints" in obj and isinstance(obj["checkpoints"], list):
                obj["checkpoints"] = obj["checkpoints"][:3]
            messages[idx]["content"] = json.dumps(obj, ensure_ascii=False)

    for idx in tool_indices[:-4]:
        try:
            obj = json.loads(messages[idx]["content"])
        except ValueError:
            continue
        if isinstance(obj, dict):
            obj.pop("critical_path_stages", None)
            obj.pop("available_tools", None)
            obj.pop("baseline_critical_path", None)
            if "checkpoints" in obj and isinstance(obj["checkpoints"], list) and len(obj["checkpoints"]) > 3:
                obj["checkpoints"] = obj["checkpoints"][:3]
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
    evaluator: str = "abc",
    selection_mode: str = "strict",
    experience_path: str | Path | None = None,
    client=None,
) -> tuple[dict, Path]:
    """Run the autonomous tool-calling RTL optimization agent on one design."""
    if evaluator not in ("abc", "sta072"):
        raise ValueError(f"Unsupported evaluator '{evaluator}'; choose 'abc' or 'sta072'")
    if selection_mode not in ("strict", "weighted"):
        raise ValueError(f"Unsupported selection_mode '{selection_mode}'; choose 'strict' or 'weighted'")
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

    synth = NativeStaEvaluator() if evaluator == "sta072" else SynthEvaluator()
    formal = FormalChecker(timeout=45)
    sim = EquivalenceChecker()

    def _is_better(cand_m: dict, inc_m: dict) -> bool:
        return improves(cand_m, inc_m, base_metrics, max_depth, selection_mode=selection_mode)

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
        cand_txt = cand.read_text(encoding="utf-8", errors="replace")
        if "so_pos" in cand_txt and "so_slot_0" in cand_txt and "always @(posedge" in cand_txt:
            st_ok, st_msg = verify_stack_equivalence(source, cand_txt, top, work / "stack_formal", timeout=45)
            if not st_ok:
                return False, f"FORMAL_FAIL: {str(st_msg)[:280]}"
            return True, "STACK_INDUCT+SIM_PROVED" if tb_p is not None else "STACK_INDUCT_PROVED"
        if "rd_neg_r" in cand_txt and "rd_NEG_DIVISOR" in cand_txt and "rd_neg_r <=" in cand_txt and "rd_cnt" in cand_txt:
            rd_ok, rd_msg = verify_radix_div_equivalence(source, cand_txt, top, work / "rdiv_formal", timeout=45)
            if not rd_ok:
                return False, f"FORMAL_FAIL: {str(rd_msg)[:280]}"
            return True, "RDIV_INDUCT+SIM_PROVED" if tb_p is not None else "RDIV_INDUCT_PROVED"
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
        if verified is True and _is_better(metrics, checkpoints[best_id]["metrics"]):
            best_id = cid
        return cp

    def _get_cp(cid: str) -> dict:
        if cid not in checkpoints:
            raise ValueError(f"Unknown checkpoint_id '{cid}'. Available: {sorted(checkpoints)}")
        return checkpoints[cid]

    # Optional cross-design persistent ExperienceStore (pre-L10 lessons & online self-learning).
    exp_store: ExperienceStore | None = None
    exp_note = ""
    design_fp = fingerprint(source)
    exp_error = None
    if experience_path is not None:
        try:
            exp_store = ExperienceStore(Path(experience_path))
            bundle = exp_store.retrieve_bundle(design_fp, source, max_skills=3, max_warnings=2, design_family=top)
            exp_parts = []
            for sk in bundle["skills"].values():
                exp_parts.append(f"  * [{sk['confidence']}] {sk['strategy']} (cond: {sk['conditions']})")
            for wn in bundle["do_not_use"].values():
                exp_parts.append(f"  * AVOID [{wn['failure_tag']}] {wn['avoid']}")
            if exp_parts:
                exp_note = "\nPRIOR VERIFIED EXPERIENCE:\n" + "\n".join(exp_parts)
        except (OSError, ValueError) as exc:
            exp_error = str(exc)
            exp_store = None

    # Cache structural summary, matched playbook hints, and dynamically filtered tool schemas once.
    struct_summary = analyze_rtl_file(gold_path, top=top)
    playbook_hints = match_playbook_hints(struct_summary, source)
    active_schemas = _select_tool_schemas(source, top, playbook_hints)
    active_tool_names = {s["function"]["name"] for s in active_schemas}
    arith_hint = _applicable_arith_hint(struct_summary, playbook_hints)
    action_log: list[dict] = []
    proved_rules: list[str] = []
    seen_calls: dict[tuple[str, str], str] = {}

    # Optional zero-token Phase 1 preload so the agent starts from strong deterministic source seeds.
    if preload_phase1_seeds:
        for p1_idx, (p1_label, p1_raw) in enumerate(source_candidates(source, top), start=1):
            try:
                p1_code = keep_other_configurations(source, p1_raw, top) if spec.parameters else p1_raw
                p1_sha = hashlib.sha256(uncomment(p1_code).strip().encode()).digest()
                if p1_sha in seen_sha:
                    continue
                p1_cp = _new_cp(f"phase1:{p1_label}", "c0", p1_code, out / f"preload_{p1_idx:02d}_{p1_label}", auto_verify=False)
                if _is_better(p1_cp["metrics"], checkpoints[best_id]["metrics"]):
                    ok_p1, msg_p1 = _sec(p1_cp["path"])
                    p1_cp["verified"] = ok_p1
                    p1_cp["verify_msg"] = msg_p1
                    if ok_p1:
                        best_id = p1_cp["id"]
            except (OSError, RuntimeError, ValueError):
                continue

    beam_called = False

    def _dispatch_tool(name: str, args: dict) -> tuple[dict, bool]:
        nonlocal best_id, beam_called
        work_idx = len(action_log) + 1
        work = out / f"step_{work_idx:02d}_{name}"
        cache_key = None
        if name in (
            "read_checkpoint", "run_arith_pass", "run_gate_pass", "run_cmp_sub_plan",
            "run_carry_borrow_plan", "run_pipe_adder_plan", "run_round_plan",
            "run_comb_div_plan", "run_radix_div_plan", "run_accum_plan", "run_stack_plan",
        ):
            cache_key = (name, json.dumps(args, sort_keys=True, ensure_ascii=False))
            if cache_key in seen_calls:
                return {
                    "status": "duplicate_skipped",
                    "existing_ref": seen_calls[cache_key],
                    "note": "Identical call already executed; reuse that checkpoint/info instead of repeating.",
                }, False
        try:
            if name == "inspect_design":
                best_cp = checkpoints[best_id]
                cp_list = sorted(
                    checkpoints.values(),
                    key=lambda x: (x["verified"] is False, ppa_cost(x["metrics"], base_metrics)),
                )
                return {
                    "top": top,
                    "evaluator": evaluator,
                    "selection_mode": selection_mode,
                    "structure": {
                        "sequential": struct_summary.get("sequential"),
                        "has_tainted_xz": struct_summary.get("has_tainted_xz"),
                        "top_cell_types": struct_summary.get("top_cell_types"),
                        "opportunities": [o.get("kind") for o in (struct_summary.get("opportunities") or [])],
                    },
                    "playbook_card_ids": [h["id"] for h in playbook_hints],
                    "applicable_arith_hint": arith_hint,
                    "baseline": _fmt_metrics(base_metrics, base_metrics),
                    "baseline_critical_path": {
                        "start": base_info.get("start_point"),
                        "end": base_info.get("end_point"),
                        "stages": (base_info.get("path_stages") or [])[:8],
                    },
                    "best_verified": _compact_cp(best_cp, base_metrics),
                    "checkpoints": [_compact_cp(c, base_metrics) for c in cp_list[:8]],
                    "abc_recipes_sample": list(RTLIL_SYNTH_RULES)[:6],
                    "mockturtle_ops": list(AVAILABLE_MT_OPS)[:6] if (use_mockturtle and mockturtle_opt.is_available()) else [],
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
                beat_best = _is_better(new_cp["metrics"], checkpoints[best_id]["metrics"])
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
                    "beats_best_verified": _is_better(new_cp["metrics"], checkpoints[best_id]["metrics"]),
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
                    "beats_best_verified": _is_better(new_cp["metrics"], checkpoints[best_id]["metrics"]),
                }, False

            if name == "run_carry_borrow_plan":
                cp = _get_cp(args["checkpoint_id"])
                cb_mode = str(args.get("mode", "carry_borrow")).strip()
                if cb_mode not in ("carry_borrow", "parallel_borrow"):
                    return {"error": f"Unknown mode '{cb_mode}'; use 'carry_borrow' or 'parallel_borrow'"}, False
                is_par = cb_mode == "parallel_borrow"
                group = int(args.get("group", 5))
                first = int(args.get("first", 4))
                high = int(args.get("high", 16))
                polarity = int(args.get("polarity", 5))
                use_x = bool(args.get("use_x", False))
                keep_pass = bool(args.get("keep_pass", True))
                start_at_first = bool(args.get("start_at_first", False))
                mux_sign = bool(args.get("mux_sign", False))
                polarity_mask = args.get("polarity_mask")
                polarity_mask = int(polarity_mask) if polarity_mask is not None else None
                post_recipe = str(args.get("post_recipe", "none") or "none").strip()
                code = generate_carry_borrow_candidate(
                    source,
                    top,
                    work / "gen",
                    parallel=is_par,
                    group=group,
                    first=first,
                    high=high,
                    polarity=polarity,
                    use_x=use_x,
                    keep_pass=keep_pass,
                    start_at_first=start_at_first,
                    mux_sign=mux_sign,
                    polarity_mask=polarity_mask,
                    post_recipe=post_recipe,
                )
                lbl = (
                    f"{cp['id']}:cb_par"
                    if is_par
                    else f"{cp['id']}:cb_g{group}f{first}h{high}p{polarity}{'x' if use_x else ''}{'k' if keep_pass else 'n'}{'s' if start_at_first else ''}{'m' if mux_sign else ''}"
                )
                if post_recipe != "none":
                    lbl += f"+{post_recipe}"
                new_cp = _new_cp(lbl, cp["id"], code, work)
                return {
                    "checkpoint": _compact_cp(new_cp, base_metrics),
                    "params": {
                        "mode": cb_mode,
                        "group": group,
                        "first": first,
                        "high": high,
                        "polarity": polarity,
                        "use_x": use_x,
                        "keep_pass": keep_pass,
                        "post_recipe": post_recipe,
                    },
                    "beats_best_verified": _is_better(new_cp["metrics"], checkpoints[best_id]["metrics"]),
                    "critical_path_stages": (new_cp["info"].get("path_stages") or [])[:8],
                }, False

            if name == "run_pipe_adder_plan":
                cp = _get_cp(args["checkpoint_id"])
                sub_chunks = int(args.get("sub_chunks", 2))
                fixup = str(args.get("fixup", "xor")).strip()
                pipe_prop = bool(args.get("pipe_prop", True))
                use_xor_co = bool(args.get("use_xor_co", False))
                defer_stage0 = bool(args.get("defer_stage0", True))
                free_shift = bool(args.get("free_shift", True))
                skip_group = int(args.get("skip_group", 3))
                skip_at = int(args.get("skip_at", -1))
                mux_carry = bool(args.get("mux_carry", False))
                use_g_mask = int(args.get("use_g_mask", 0))
                factor_fixup_at = int(args.get("factor_fixup_at", 0))
                carry_tree = str(args.get("carry_tree", "block_skip")).strip()
                code = generate_pipe_adder_candidate(
                    source,
                    top,
                    sub_chunks=sub_chunks,
                    fixup=fixup,
                    pipe_prop=pipe_prop,
                    use_xor_co=use_xor_co,
                    defer_stage0=defer_stage0,
                    free_shift=free_shift,
                    skip_group=skip_group,
                    skip_at=skip_at,
                    mux_carry=mux_carry,
                    use_g_mask=use_g_mask,
                    factor_fixup_at=factor_fixup_at,
                    carry_tree=carry_tree,
                )
                lbl = (
                    f"{cp['id']}:pa_fs_sc{sub_chunks}sg{skip_group}sa{skip_at}mc{int(mux_carry)}_{carry_tree[:2]}_{fixup}_pp{int(pipe_prop)}"
                    if free_shift
                    else f"{cp['id']}:pa_sc{sub_chunks}_{fixup}_pp{int(pipe_prop)}_d{int(defer_stage0)}"
                )
                new_cp = _new_cp(lbl, cp["id"], code, work)
                return {
                    "checkpoint": _compact_cp(new_cp, base_metrics),
                    "params": {
                        "sub_chunks": sub_chunks,
                        "fixup": fixup,
                        "pipe_prop": pipe_prop,
                        "use_xor_co": use_xor_co,
                        "defer_stage0": defer_stage0,
                        "free_shift": free_shift,
                        "skip_group": skip_group,
                        "skip_at": skip_at,
                        "mux_carry": mux_carry,
                        "use_g_mask": use_g_mask,
                        "factor_fixup_at": factor_fixup_at,
                        "carry_tree": carry_tree,
                    },
                    "beats_best_verified": _is_better(new_cp["metrics"], checkpoints[best_id]["metrics"]),
                    "critical_path_stages": (new_cp["info"].get("path_stages") or [])[:8],
                }, False

            if name == "run_round_plan":
                cp = _get_cp(args["checkpoint_id"])
                tie_split = bool(args.get("tie_split", True))
                skip_taps = args.get("skip_taps")
                shared_lo = int(args.get("shared_lo", 5))
                aoi_lo = int(args.get("aoi_lo", -1))
                aoi_hi = int(args.get("aoi_hi", -1))
                code = generate_round_candidate(
                    source,
                    top,
                    tie_split=tie_split,
                    skip_taps=skip_taps,
                    shared_lo=shared_lo,
                    aoi_lo=aoi_lo,
                    aoi_hi=aoi_hi,
                )
                tap_s = "_".join(str(x) for x in skip_taps) if skip_taps else "auto"
                lbl = f"{cp['id']}:rnd_t{int(tie_split)}_s{tap_s}_sh{shared_lo}_a{aoi_lo}_{aoi_hi}"
                new_cp = _new_cp(lbl, cp["id"], code, work)
                return {
                    "checkpoint": _compact_cp(new_cp, base_metrics),
                    "params": {
                        "tie_split": tie_split, "skip_taps": skip_taps,
                        "shared_lo": shared_lo, "aoi_lo": aoi_lo, "aoi_hi": aoi_hi,
                    },
                    "beats_best_verified": _is_better(new_cp["metrics"], checkpoints[best_id]["metrics"]),
                }, False

            if name == "run_comb_div_plan":
                cp = _get_cp(args["checkpoint_id"])
                split = int(args.get("split", 5))
                keep_take = bool(args.get("keep_take", True))
                post_recipe = str(args.get("post_recipe", "none") or "none").strip()
                code = generate_comb_div_candidate(source, top, split=split, keep_take=keep_take)
                if post_recipe != "none":
                    if post_recipe not in XSAFE_RECIPES:
                        return {"error": f"Unknown post_recipe '{post_recipe}'"}, False
                    code = generate_rtlil_candidate(code, source, top, post_recipe, work / "post")
                lbl = f"{cp['id']}:cdiv_s{split}{'k' if keep_take else 'n'}" + (f"+{post_recipe}" if post_recipe != "none" else "")
                new_cp = _new_cp(lbl, cp["id"], code, work)
                return {
                    "checkpoint": _compact_cp(new_cp, base_metrics),
                    "params": {"split": split, "keep_take": keep_take, "post_recipe": post_recipe},
                    "beats_best_verified": _is_better(new_cp["metrics"], checkpoints[best_id]["metrics"]),
                }, False

            if name == "run_radix_div_plan":
                cp = _get_cp(args["checkpoint_id"])
                sub_split = int(args.get("sub_split", 3))
                neg_split = int(args.get("neg_split", 3))
                keep_ctrl = bool(args.get("keep_ctrl", True))
                code = generate_radix_div_candidate(
                    source, top, sub_split=sub_split, neg_split=neg_split, keep_ctrl=keep_ctrl
                )
                lbl = f"{cp['id']}:rdiv_s{sub_split}n{neg_split}{'k' if keep_ctrl else 'n'}"
                new_cp = _new_cp(lbl, cp["id"], code, work, auto_verify=True)
                return {
                    "checkpoint": _compact_cp(new_cp, base_metrics),
                    "params": {"sub_split": sub_split, "neg_split": neg_split, "keep_ctrl": keep_ctrl},
                    "verified": new_cp["verified"],
                    "verify_msg": new_cp["verify_msg"],
                    "beats_best_verified": new_cp["verified"] is True and _is_better(new_cp["metrics"], checkpoints[best_id]["metrics"]),
                }, False

            if name == "run_accum_plan":
                cp = _get_cp(args["checkpoint_id"])
                ungated_p = bool(args.get("ungated_p", True))
                skip_group = int(args.get("skip_group", 3))
                neg_g_mask = int(args.get("neg_g_mask", 0x21))
                half_sum_xor = bool(args.get("half_sum_xor", True))
                absorb_gp = bool(args.get("absorb_gp", False))
                code = generate_accum_candidate(
                    source,
                    top,
                    ungated_p=ungated_p,
                    skip_group=skip_group,
                    neg_g_mask=neg_g_mask,
                    half_sum_xor=half_sum_xor,
                    absorb_gp=absorb_gp,
                )
                lbl = f"{cp['id']}:acc_u{int(ungated_p)}sg{skip_group}m{neg_g_mask:x}h{int(half_sum_xor)}a{int(absorb_gp)}"
                new_cp = _new_cp(lbl, cp["id"], code, work)
                if cache_key:
                    seen_calls[cache_key] = new_cp["id"]
                return {
                    "checkpoint": _compact_cp(new_cp, base_metrics),
                    "params": {
                        "ungated_p": ungated_p,
                        "skip_group": skip_group,
                        "neg_g_mask": neg_g_mask,
                        "half_sum_xor": half_sum_xor,
                        "absorb_gp": absorb_gp,
                    },
                    "beats_best_verified": _is_better(new_cp["metrics"], checkpoints[best_id]["metrics"]),
                }, False

            if name == "run_stack_plan":
                cp = _get_cp(args["checkpoint_id"])
                inv_mask = int(args.get("inv_mask", 0b1011))
                drop_pop_clear = bool(args.get("drop_pop_clear", True))
                code = generate_stack_candidate(
                    source,
                    top,
                    inv_mask=inv_mask,
                    drop_pop_clear=drop_pop_clear,
                )
                lbl = f"{cp['id']}:stk_inv{inv_mask:x}_d{int(drop_pop_clear)}"
                new_cp = _new_cp(lbl, cp["id"], code, work, auto_verify=True)
                return {
                    "checkpoint": _compact_cp(new_cp, base_metrics),
                    "params": {"inv_mask": inv_mask, "drop_pop_clear": drop_pop_clear},
                    "verified": new_cp["verified"],
                    "verify_msg": new_cp["verify_msg"],
                    "beats_best_verified": new_cp["verified"] is True and _is_better(new_cp["metrics"], checkpoints[best_id]["metrics"]),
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
                hypothesis = str(args.get("hypothesis", ""))[:200]
                guard = str(args.get("guard", ""))[:200]
                prev_best_m = checkpoints[best_id]["metrics"]
                new_cp = _new_cp(f"{cp['id']}:llm_rw_{work_idx}", cp["id"], raw_code, work, auto_verify=True)
                if exp_store is not None:
                    try:
                        if new_cp["verified"] is True and _is_better(new_cp["metrics"], prev_best_m):
                            st_txt = (hypothesis or rationale).strip()[:200]
                            cd_txt = (guard or "Verify 4-state equivalence and boundary conditions.").strip()[:140]
                            if st_txt:
                                tags = tuple(sorted(structural_features(source)))[:4] or ("mux",)
                                exp_store.record(
                                    Skill(tags, st_txt, cd_txt),
                                    design_fp, source, raw_code, prev_best_m, new_cp["metrics"],
                                    f"agent_online:{top}:T{work_idx}", source="agent_online",
                                    design_family=top, allow_seed=True,
                                )
                        elif new_cp["verified"] is False:
                            ftag, _ = classify_failure(new_cp["verify_msg"])
                            st_tags = structural_features(source)
                            exp_store.record_anti_pattern(
                                tuple(sorted(st_tags))[:4] or ("mux",),
                                (f"Rewrite failed {ftag}: " + str(new_cp["verify_msg"])[:140]),
                                (guard or "Check 4-state equivalence and reset/enable semantics.")[:140],
                                design_fp, ftag, f"agent_online:{top}:T{work_idx}",
                                sequential=("register" in st_tags), source="agent_online", design_family=top,
                            )
                    except (OSError, ValueError):
                        pass
                out_payload = {
                    "rationale": rationale,
                    "checkpoint": _compact_cp(new_cp, base_metrics),
                    "verified": new_cp["verified"],
                    "verify_msg": new_cp["verify_msg"],
                    "beats_best_verified": new_cp["verified"] is True and _is_better(new_cp["metrics"], checkpoints[best_id]["metrics"]),
                    "critical_path_stages": (new_cp["info"].get("path_stages") or [])[:8],
                }
                if hypothesis:
                    out_payload["hypothesis"] = hypothesis
                if guard:
                    out_payload["guard"] = guard
                return out_payload, False

            if name == "run_pareto_beam":
                beam_called = True
                cids = list(dict.fromkeys(args.get("checkpoint_ids") or []))[:4]
                if not cids:
                    return {"error": "Provide 1-4 checkpoint_ids"}, False
                seeds = []
                for cid in cids:
                    cp = _get_cp(cid)
                    seeds.append({"label": cp["id"], "elab": cp["elab"]})
                inc_m = checkpoints[best_id]["metrics"]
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
                    selection_mode=selection_mode,
                )
                if winner is not None:
                    win_code = winner["path"].read_text(encoding="utf-8")
                    cp_counter_cp = _new_cp(f"beam:{winner['chain']}", cids[0], win_code, work / "winner", auto_verify=False)
                    cp_counter_cp["verified"] = True
                    cp_counter_cp["verify_msg"] = "verified by beam_search"
                    if _is_better(cp_counter_cp["metrics"], checkpoints[best_id]["metrics"]):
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
                    if ok and _is_better(cp["metrics"], checkpoints[best_id]["metrics"]):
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
                    if ok and _is_better(checkpoints[req_id]["metrics"], checkpoints[best_id]["metrics"]):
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
    playbook_brief = format_playbook_for_prompt(playbook_hints)
    user_init = (
        f"Optimize module `{top}` (baseline: {json.dumps(_fmt_metrics(base_metrics, base_metrics))})."
        f"{preloaded_note} "
        f"You have up to {max_turns} turns and {token_limit} tokens. "
        "Inspect the design first, follow the matched playbook hints and discipline (state guard & falsifier before rewrites), "
        "make decisive high-leverage optimizations (tools + bold structural rewrites where warranted), "
        "polish diverse candidates with `run_pareto_beam`, verify your winner, and call `finish`."
        + (f"\n{playbook_brief}" if playbook_brief else "")
        + exp_note
    )
    messages: list[dict] = [
        {"role": "system", "content": _build_system_prompt(evaluator, selection_mode, active_tool_names)},
        {"role": "user", "content": user_init},
    ]

    done = False
    turns_used = 0
    trunc_retries = 0
    eff_reasoning = reasoning_effort
    for turn in range(1, max_turns + 1):
        turns_used = turn
        try:
            msg = client.chat_with_tools(
                messages,
                active_schemas,
                tool_choice="auto",
                max_tokens_override=max_output_tokens,
                reasoning_effort=eff_reasoning,
            )
        except ModelUnavailable as exc:
            agent_status = f"stopped: {exc}"
            break
        except ValueError as exc:
            if "finish_reason=length" in str(exc) and trunc_retries < 2:
                trunc_retries += 1
                # Disable thinking on retry so the model immediately emits concrete tool calls.
                eff_reasoning = "none"
                messages.append({
                    "role": "user",
                    "content": (
                        "Your previous response hit the token limit. Emit concrete tool call(s) immediately "
                        "(e.g. `run_pareto_beam` on your best checkpoints, or `finish`)."
                    ),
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
            if fn_name in (
                "read_checkpoint", "run_arith_pass", "run_gate_pass", "run_cmp_sub_plan",
                "run_carry_borrow_plan", "run_pipe_adder_plan", "run_round_plan",
                "run_comb_div_plan", "run_radix_div_plan", "run_stack_plan",
            ) and isinstance(result_obj, dict) and "error" not in result_obj and result_obj.get("status") != "duplicate_skipped":
                ck = (fn_name, json.dumps(parsed_args, sort_keys=True, ensure_ascii=False))
                ref = (result_obj.get("checkpoint") or {}).get("id") or result_obj.get("checkpoint_id") or "done"
                seen_calls[ck] = str(ref)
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
                if turns_left <= 2 or tokens_left_est < 20000:
                    top_seeds = [
                        c["id"]
                        for c in sorted(
                            [cp for cp in checkpoints.values() if cp["verified"] is not False],
                            key=lambda x: (x["id"] != best_id, ppa_cost(x["metrics"], base_metrics)),
                        )[:3]
                    ]
                    msg_payload["budget"]["hint"] = (
                        f"Wrap up now: call run_pareto_beam(checkpoint_ids={top_seeds}) if not yet run, then call finish."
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

    # Safety net 1: verify any unverified top-3 promising candidates before exiting.
    unverified_promising = sorted(
        [
            cp for cp in checkpoints.values()
            if cp["verified"] is None and _is_better(cp["metrics"], checkpoints[best_id]["metrics"])
        ],
        key=lambda x: ppa_cost(x["metrics"], base_metrics),
    )[:3]
    for cp in unverified_promising:
        ok, msg = _sec(cp["path"])
        cp["verified"] = ok
        cp["verify_msg"] = msg
        if ok and _is_better(cp["metrics"], checkpoints[best_id]["metrics"]):
            best_id = cp["id"]

    # Safety net 2: if the agent stopped early (token/turn/length cap) without ever running
    # Pareto Beam Search, perform one zero-token beam polish on the top diverse verified/feasible seeds.
    if not beam_called and not done and agent_status.startswith("stopped:"):
        seed_pool = sorted(
            [cp for cp in checkpoints.values() if cp["verified"] is not False],
            key=lambda x: (x["id"] != best_id, ppa_cost(x["metrics"], base_metrics)),
        )[:3]
        if seed_pool:
            sn_work = out / "safety_net_beam"
            winner, records = beam_search.run_pareto_beam(
                [{"label": s["id"], "elab": s["elab"]} for s in seed_pool],
                source,
                top,
                spec,
                base_metrics,
                checkpoints[best_id]["metrics"],
                sn_work,
                measure_fn=_measure,
                sec_fn=_sec,
                max_depth=max_depth,
                workers=beam_workers,
                use_mockturtle=use_mockturtle,
                selection_mode=selection_mode,
            )
            action_log.append({
                "turn": turns_used,
                "tool": "safety_net_pareto_beam",
                "args": {"checkpoint_ids": [s["id"] for s in seed_pool]},
                "result": {
                    "status": "improved" if winner is not None else "no_improvement",
                    "chain": winner["chain"] if winner is not None else None,
                    "checked": len(records),
                },
            })
            if winner is not None:
                win_code = winner["path"].read_text(encoding="utf-8")
                sn_cp = _new_cp(f"beam:{winner['chain']}", seed_pool[0]["id"], win_code, sn_work / "winner", auto_verify=False)
                sn_cp["verified"] = True
                sn_cp["verify_msg"] = "verified by safety_net beam_search"
                if _is_better(sn_cp["metrics"], checkpoints[best_id]["metrics"]):
                    best_id = sn_cp["id"]

    best_cp = checkpoints[best_id]
    opt_dest = out / "optimized.v"
    opt_dest.write_bytes(best_cp["path"].read_bytes())

    base_a, final_a = float(base_metrics["area"]), float(best_cp["metrics"]["area"])
    base_d, final_d = _dval(base_metrics), _dval(best_cp["metrics"])
    both_smaller = (final_a <= base_a + 1e-9) and (final_d <= base_d + 1e-9)
    improved = (best_id != "c0") and _is_better(best_cp["metrics"], base_metrics)
    report = {
        "top": top,
        "mode": "tool-agent",
        "evaluator": evaluator,
        "selection_mode": selection_mode,
        "model": getattr(client, "active_model", "unknown"),
        "status": agent_status,
        "summary": final_summary,
        "turns_used": turns_used,
        "tool_calls": len(action_log),
        "proved_rules": proved_rules,
        "playbook_cards": [h["id"] for h in playbook_hints],
        "experience_loaded": bool(exp_note),
        "experience_error": exp_error,
        "baseline": base_metrics,
        "final": best_cp["metrics"],
        "winner_id": best_id,
        "winner_label": best_cp["label"],
        "selection": "verified_candidate" if improved else "baseline_fallback",
        "delta_area_pct": round((final_a - base_a) / base_a * 100.0, 2) if base_a else 0.0,
        "delta_delay_pct": round((final_d - base_d) / base_d * 100.0, 2) if base_d else 0.0,
        "weighted_gain_pp": weighted_gain_pp(best_cp["metrics"], base_metrics),
        "both_smaller": both_smaller,
        "prompt_tokens": int(getattr(client, "prompt_tokens", 0)),
        "completion_tokens": int(getattr(client, "completion_tokens", 0)),
        "api_attempts": int(getattr(client, "attempts", 0)),
        "runtime_s": round(perf_counter() - t0, 3),
        "actions": action_log,
        "optimized_path": str(opt_dest),
    }
    (out / "report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    return report, out
