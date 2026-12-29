"""Structured, design-independent RTL optimization playbook distilled from L8/L9 exploration.

Encodes transferable recognition clues, algorithmic/structural candidate ideas,
mandatory equivalence preconditions (guards), negative transfer lessons (anti-patterns),
and evaluator-sensitivity warnings without referencing any benchmark name or case ID.
"""

from __future__ import annotations

import re

from src.utils.verilog_helper import uncomment


# Concise methodology prompt adapted from AGENTS / AGENT_PLAYBOOK:
# hypothesis -> distinct structural candidates -> precondition/falsifier -> measure -> prove -> decide.
PLANNER_METHOD_PROMPT = (
    "PLAYBOOK DISCIPLINE:\n"
    "1. First state which signals affect each output and under what conditions (enable/reset/sign/mode/valid).\n"
    "2. Prefer structurally distinct candidates over micro-tweaks of one shape; write a checkable equivalence "
    "precondition (`guard`) and one falsifying edge case before each rewrite.\n"
    "3. Never guess numeric PPA gains; trust only Nangate45 measurements from THIS evaluator (Yosys 0.33 + ABC stime). "
    "Parameter winners invert across mappers/widths (e.g., carry-skip geometry tuned for one STA ranked #37 on ABC), "
    "so re-measure and re-tune on the target evaluator.\n"
    "4. On FORMAL_FAIL/SIM_FAIL, read the differing `gold=` vs `opt=` bit and witness, explain which precondition "
    "broke (numeric vs X-propagation vs reset/hold), then fix or revert.\n"
    "5. Reserve exploration for promising tools first, then run `run_pareto_beam` to polish diverse verified seeds."
)


PLAYBOOK_CARDS: tuple[dict, ...] = (
    {
        "id": "logical_rshift_decode",
        "title": "Shared control decoding for logical right shifters",
        "strategy": (
            "Call `run_arith_pass(op='shared-shift-decode')` first. For fixed-width unsigned logical right shifts, "
            "decode two control bits once and reuse upper mux results across lower output banks (8b single-lane or "
            "16/32/64b fused non-adjacent 2-stage decode)."
        ),
        "guard": "Zero-filling unsigned logical right shift only; reject arithmetic sign-extension, rotates, or off-by-one padding.",
        "anti_pattern": "Avoid expanding Cartesian per-output decode permutations (zero gain over shared high-bit decode; L9 lanes1).",
        "tools": ["run_arith_pass:shared-shift-decode", "run_pareto_beam"],
    },
    {
        "id": "sign_mag_carry_borrow",
        "title": "Conditional magnitude add/sub with shared carry/borrow",
        "strategy": (
            "Try BOTH `carry_borrow` (shared `p = (a^b) ^ {W{same}}` + carry-skip bypass + alternating `a[i]`/`~b[i]` "
            "comparator) AND `parallel_borrow` (widened `{1'b0,a}-{1'b0,b}` reusing MSB borrow & `|x`) via "
            "`run_carry_borrow_plan` (and test ABC `post_recipe`). On narrow/medium widths `parallel_borrow` often wins "
            "delay while `carry_borrow` cuts area sharply; tune `(group, first, high, polarity, use_x, start_at_first, mux_sign)` for the active evaluator."
        ),
        "guard": (
            "Comparison is used only on opposite signs (where `a[i] != b[i]` makes `a[i] == ~b[i]`). "
            "Verify same-sign subtraction zero, opposite-sign ties (second operand sign), and zero-sign suppression."
        ),
        "anti_pattern": (
            "Do NOT replace whole module with plain two's-complement subtract, and do NOT rely on STA-tuned skip parameters "
            "without ABC re-measurement (L9 ABC best: group=5,first=4,high=16,polarity=5,use_x=0). Avoid tweaking sparse "
            "bit-by-bit skip spans when area/delay stalls (L9 skipcmp3/align3)."
        ),
        "tools": ["run_carry_borrow_plan", "run_arith_pass:share-carry-borrow", "run_arith_pass:share-borrow-compare", "run_pareto_beam"],
    },
    {
        "id": "late_cin_rounding",
        "title": "Late-arriving mode/remainder incrementer & rounding",
        "strategy": (
            "Call `run_round_plan` first to apply bit-0 tie-split + factored `advance`/`up` + tunable skip taps "
            "(e.g., `skip_taps=[8,15]`, `shared_lo=5`, `aoi_lo=13, aoi_hi=15`) and compare against "
            "`run_arith_pass(op='speculative-late-inc')`; then polish the top 1-3 distinct seeds with `run_pareto_beam`."
        ),
        "guard": "Verify RNE half-way ties, directed rounding modes, all-ones overflow, exact zero/sign, and exact explicit `x` on illegal modes.",
        "anti_pattern": "Do NOT fold explicit `1'bx`/`'hx` outputs on illegal mode branches to 0/1; 4-state SEC will reject it. After changing bit-0 control, re-evaluate upper group boundaries (L9 refine2).",
        "tools": ["run_round_plan", "run_arith_pass:speculative-late-inc", "run_arith_pass:late-cin-prefix-inc", "run_pareto_beam"],
    },
    {
        "id": "cmp_sub_chain_divider",
        "title": "Chained unsigned compare-subtract (combinational divider)",
        "strategy": (
            "Call `run_comb_div_plan` first (try `split=4,5,6`, `keep_take=true/false`, optional `post_recipe='xsafe-simple-bal'`) "
            "to share `bn = ~B`, reuse `delta` as carry-MUX select, and split strict compare into low ripple + high lookahead. "
            "Also compare `run_cmp_sub_plan` / `run_arith_pass(cmp-sub-*)`, then polish top seeds with `run_pareto_beam`."
        ),
        "guard": "Keep compare and subtract initial carry independent; preserve strict `>`, equality-no-subtract, div-by-zero, (W+1)-bit trial MSB, and step truncation.",
        "anti_pattern": "NEGATIVE TRANSFER (L9 stage4): comparator `a`/`~b` polarity swapping from sign-mag adders does NOT improve shared-divisor restoring dividers.",
        "tools": ["run_comb_div_plan", "run_cmp_sub_plan", "run_arith_pass:cmp-sub-alt-odd", "run_pareto_beam"],
    },
    {
        "id": "multi_input_accum",
        "title": "Multi-cycle gated accumulator with duplicate/counter state",
        "strategy": (
            "Call `run_accum_plan` first to explore compact 3-bit phase state encoding + dead duplicate register removal "
            "with tunable `ungated_p` (true/false), `skip_group` (0/2/3), `neg_g_mask` (e.g. 0, 0x21), `half_sum_xor`, "
            "and `absorb_gp=true/false` (CMOS `g=g&p` absorption cuts area & STA delay strongly!). "
            "Then polish the top 1-3 distinct configs with `run_pareto_beam`."
        ),
        "guard": "Check every cycle: async/sync reset, back-to-back streams, final tick, invalid/pause ticks, and output hold. Do NOT reinterpret valid_in as a pause/stall.",
        "anti_pattern": "Do NOT blindly defer retain gating past the MSB bits without proving carry-implies-retain; L9 split5 yielded 0 gain.",
        "tools": ["run_accum_plan", "propose_verilog_rewrite", "run_pareto_beam"],
    },
    {
        "id": "shallow_stack_occupancy",
        "title": "Shallow pointer-based LIFO/stack buffer",
        "strategy": (
            "Call `run_stack_plan` first to rewrite into monotonic thermometer occupancy flags (`levels[0..D-2]` + `FULL`) "
            "with tunable `inv_mask` (e.g. 0, 11=0b1011, 15=0b1111) and `drop_pop_clear=true/false` — it auto-verifies via "
            "a sound protocol-free inductive state-relation proof + 5-step clock BMC! Note: avoid overwriting a verified "
            "`run_stack_plan` win with unverified beam rewrites that change register encoding."
        ),
        "guard": (
            "When `EN==0`, even `Rst` is NOT sampled; `FULL` may retain its previous value across `Rst==1` in some specs. "
            "Preserve live words, post-pop hold, invalid-read `x` (4-state), empty/full overflow/underflow guards."
        ),
        "anti_pattern": "Do NOT drop `read_valid` X masking or force `FULL <= 0` on reset unless the original RTL actually assigns `FULL` during reset.",
        "tools": ["run_stack_plan", "propose_verilog_rewrite", "run_pareto_beam"],
    },
    {
        "id": "pipelined_wide_adder",
        "title": "Multi-stage pipelined wide adder",
        "strategy": (
            "Call `run_pipe_adder_plan` with `free_shift=true`, `sub_chunks=2`, `fixup='xor'`, `pipe_prop=true`, "
            "`skip_group=3`, `skip_at=6`, `mux_carry=true`, `use_g_mask=110`, `factor_fixup_at=3` FIRST, comparing "
            "`carry_tree='kogge_keep'` (fastest STA), `'block_skip'` (smallest area), and `'kogge_stone'` (strong on ABC)! "
            "Do NOT forget to feed your top 1-3 distinct seeds into `run_pareto_beam` before finishing."
        ),
        "guard": "Keep exact cycle latency, `o_en` valid/bubble alignment, async/sync reset, invalid-cycle hold, full-width carry propagation, and non-default parameter behavior.",
        "anti_pattern": "Check chunk alignment carefully: pipelined propagate flags must come from the same input beat as their partial sum (L9 local7/pick7/correct7).",
        "tools": ["run_pipe_adder_plan", "propose_verilog_rewrite", "run_arith_pass:late-cin-prefix-inc", "run_pareto_beam"],
    },
    {
        "id": "iterative_radix_div",
        "title": "Iterative radix-2 signed/unsigned divider",
        "strategy": (
            "Call `run_radix_div_plan` first (try `sub_split=3/4/5`, `neg_split=3/4`, `keep_ctrl=true/false`) — it "
            "replaces saved operand buses with 2 sign FFs, drops redundant `NEG_DIVISOR` MSB, derives `start_cnt = |cnt`, "
            "compacts conditional negate, splits cycle enables, and auto-verifies via sound inductive state-relation proof! "
            "Note: avoid overwriting a verified `run_radix_div_plan` win with unverified beam rewrites that alter state encoding."
        ),
        "guard": "Check zero divisor, minimum signed value, backpressure while result is unaccepted, reset, abort, and done-cycle edge cases.",
        "anti_pattern": "NEGATIVE RESULT (L6): deleting the idle guard failed formal induction — keep the idle/valid guard intact.",
        "tools": ["run_radix_div_plan", "propose_verilog_rewrite", "run_pareto_beam"],
    },
    {
        "id": "generic_eqsat_mul",
        "title": "Word-level arithmetic & mux/partial-product factoring",
        "strategy": (
            "Try `egglog-eqsat`, `mcm-share`, `addsub-mux-share`, `native-multiplier`, `mux-mul-share`, or propose & "
            "formally SAT-prove a custom word-level rewrite via `propose_egglog_rule`, then polish with `run_pareto_beam`."
        ),
        "guard": "Match operand signedness and exact bit widths; avoid truncation or sign-extension mismatches.",
        "anti_pattern": "Do not apply unproved algebraic rewrites across mixed signed/unsigned expressions.",
        "tools": ["run_arith_pass:egglog-eqsat", "run_arith_pass:mcm-share", "run_arith_pass:addsub-mux-share", "propose_egglog_rule", "run_pareto_beam"],
    },
    {
        "id": "mux_arith_sharing",
        "title": "Mutually exclusive add/sub resource sharing behind mux/if-else",
        "strategy": (
            "Call `run_arith_pass(op='mux-mul-share')` (hoists wide `$add`/`$sub` out of `$mux`/`$pmux` into one shared "
            "unit behind narrower operand muxes), then polish with `run_pareto_beam` (especially `mt-sop-crit`/`xsafe-simple-gates`)."
        ),
        "guard": "Verify identical operand widths, signedness, and carry/extension bits across all mutually exclusive branches.",
        "anti_pattern": "Do not share across different signedness or drop extension bits from `output [W:0]` sums.",
        "tools": ["run_arith_pass:mux-mul-share", "run_pareto_beam"],
    },
    {
        "id": "mcm_sharing",
        "title": "Multiple constant multiplication (MCM) shift-add DAG sharing",
        "strategy": (
            "Call `run_arith_pass(op='mcm-share')` to factor shared odd kernels across constant multiplies of the same input "
            "(e.g., `t=9*x`, `23*x=(x<<5)-t`, `81*x=(t<<3)+t`), then check delay carefully and polish with `run_pareto_beam`."
        ),
        "guard": "Preserve exact modulo-2^W truncation and signedness across intermediate kernel widths.",
        "anti_pattern": "Avoid chaining deep serial shift-add trees when delay_ps regresses; verify timing alongside area.",
        "tools": ["run_arith_pass:mcm-share", "run_arith_pass:egglog-eqsat", "run_pareto_beam"],
    },
    {
        "id": "fsm_state_opt",
        "title": "Deterministic FSM equivalent-state merging & encoding minimization",
        "strategy": (
            "Try `fsm-state-min` (iterative output/next-state partition refinement, e.g., Hopcroft minimization) or propose "
            "a compact state-table rewrite merging states with identical outputs and successor equivalence classes; "
            "verify reset, unreachable/default transitions, and unknown initial state."
        ),
        "guard": "Group by (output, next_state_class) and iterate to a fixed point; preserve reset target and default behavior.",
        "anti_pattern": "Do NOT guess ad-hoc factored Boolean equations without proving every state/input transition cell.",
        "tools": ["propose_verilog_rewrite", "run_pareto_beam"],
    },
    {
        "id": "memory_folding",
        "title": "Disjoint-lifetime register array folding",
        "strategy": (
            "When multiple identically shaped arrays (`memA`, `memB`, ...) are accessed in disjoint FSM phases with fresh writes "
            "before reads, fold them into a single shared array; recheck critical-path delay after folding and polish with `run_pareto_beam`."
        ),
        "guard": "Prove no live value in one array is read after another phase overwrites the folded bank; preserve reset & write enables.",
        "anti_pattern": "Do NOT fold arrays that overlap in live state lifetimes or omit per-phase write-before-read verification.",
        "tools": ["propose_verilog_rewrite", "run_pareto_beam"],
    },
    {
        "id": "register_retiming",
        "title": "Input-register reduction retiming & balancing",
        "strategy": (
            "When pure delay registers `r_i <= in_i` (identical clock/reset, no other fanout) feed a registered combinational "
            "reduction `out <= f(r_1, r_2, ...)`, register the reduction first (`tmp <= f(in_1, in_2, ...)`) "
            "and keep the output stage (`out <= tmp`). Reset tmp to the reduction of the original register reset values."
        ),
        "guard": "Confirm identical clock/reset/enable on all moved FFs and zero external reads of the removed intermediate registers.",
        "anti_pattern": "Do NOT change pipeline latency or move registers across asymmetric resets/enables.",
        "tools": ["propose_verilog_rewrite", "run_pareto_beam"],
    },
)


_CARD_BY_ID = {c["id"]: c for c in PLAYBOOK_CARDS}


def match_playbook_hints(struct_summary: dict, source: str, *, max_cards: int = 3) -> list[dict]:
    """Select concise, design-independent playbook cards from structural/RTLIL cues."""
    clean = uncomment(source)
    opps = {o.get("kind") for o in (struct_summary.get("opportunities") or [])}
    cells = struct_summary.get("top_cell_types") or {}
    seq = bool(struct_summary.get("sequential"))
    has_xz = bool(struct_summary.get("has_tainted_xz")) or bool(
        re.search(r"\b\d*'[bBhHoOdD][0-9a-fA-F_]*[xXzZ?]", clean)
    )
    matched: list[str] = []

    def _add(cid: str):
        if cid in _CARD_BY_ID and cid not in matched:
            matched.append(cid)

    # 1. Logical right shifter (combinational, $shr or mux tree with shift bits)
    if not seq and not has_xz and (
        "$shr" in cells or (cells.get("$mux", 0) >= 8 and len(cells) <= 3 and "$add" not in cells)
    ):
        _add("logical_rshift_decode")

    # 1b. Mutually exclusive wide add/sub behind mux/if-else (e.g., `if (s) z=a+b; else z=c+d;`)
    if not seq and not has_xz and (
        (cells.get("$add", 0) + cells.get("$sub", 0)) >= 2
        and (cells.get("$mux", 0) + cells.get("$pmux", 0)) >= 1
        and "addsub_branch" not in opps
    ):
        _add("mux_arith_sharing")

    # 1c. Multiple constant multiplications sharing an input variable
    const_muls = re.findall(r"\b\d+\s*\*\s*[a-zA-Z_]\w*|\b[a-zA-Z_]\w*\s*\*\s*\d+\b", clean)
    if not seq and len(set(const_muls)) >= 2:
        _add("mcm_sharing")

    # 2. Sign-magnitude conditional add/sub (combinational $add + $sub + ($gt|$lt) + $mux)
    if not seq and not has_xz and ("addsub_branch" in opps or ("$add" in cells and "$sub" in cells)):
        if "$gt" in cells or "$lt" in cells or re.search(r"\b[><]\b", clean):
            _add("sign_mag_carry_borrow")

    # 3. Late-carry-in rounding / incrementer (combinational with explicit X or $pmux + $add)
    if not seq and (has_xz or "$pmux" in cells) and ("$add" in cells or re.search(r"\+\s*(?:1'b1|\w+)", clean)):
        _add("late_cin_rounding")

    # 4. Compare-subtract chain (combinational restoring divider, etc.)
    if "cmp_sub_chain" in opps:
        _add("cmp_sub_chain_divider")

    # 5a. Detect multiple identically shaped sequential register arrays (memory folding)
    arr_decls = re.findall(
        r"\b(?:reg|logic)\s*(\[[^]]+\])\s*\w+\s*(\[[^]]+\])\s*;",
        clean,
    )
    has_multi_array = seq and (
        len(arr_decls) >= 2
        and any(arr_decls.count(shape) >= 2 for shape in set(arr_decls))
    )
    if has_multi_array:
        _add("memory_folding")

    # 5b. Detect deterministic FSM (`case (state)` + sequential state register, no wide multiplier)
    is_fsm_shape = seq and bool(
        re.search(r"\bcase\s*\(\s*\w*(?:state|st|fsm|cur)\w*\s*\)", clean, re.I)
    ) and not has_multi_array and "$mul" not in cells
    if is_fsm_shape:
        _add("fsm_state_opt")

    # 5c. Detect input-register reduction retiming (`r_a <= in_a; r_b <= in_b; out <= r_a + r_b + ...`)
    delay_assigns = re.findall(r"\b([a-zA-Z_]\w*)\s*<=\s*([a-zA-Z_]\w*)\s*;", clean)
    has_input_reg_reduction = seq and not has_multi_array and len(delay_assigns) >= 2 and bool(
        re.search(r"<=\s*[a-zA-Z_]\w*(?:\s*[+&|^]\s*[a-zA-Z_]\w*){1,}", clean)
    )
    if has_input_reg_reduction and "pipeline_adder" not in opps:
        _add("register_retiming")

    # 5d. Multi-cycle gated accumulator (skip pure FSMs and multi-array memory folding!)
    if seq and not is_fsm_shape and not has_multi_array and (
        "dup_reg_accum" in opps
        or (cells.get("$add", 0) in (1, 2) and not has_xz and "pipeline_adder" not in opps and not has_input_reg_reduction)
    ):
        _add("multi_input_accum")

    # 6. Shallow stack / buffer (single sequential array `reg [...] mem [...]`)
    if seq and arr_decls and not has_multi_array:
        _add("shallow_stack_occupancy")

    # 8. Iterative radix-2 / shift-subtract sequential divider (check BEFORE pipeline_adder:
    # conditional negates + counter produce `$add` counts that can mimic a pipelined adder).
    has_cond_neg = bool(re.search(r"~\s*[\{\w][^;\n]*\+\s*1(?:'b1)?", clean))
    has_handshake = bool(re.search(r"\b(?:ready|valid)\b", clean, re.I)) and ("$ne" in cells or "$eq" in cells or "$sdffe" in cells or has_cond_neg)
    is_iter_div_shape = seq and not has_multi_array and (
        ("$sub" in cells and "$neg" in cells)
        or (has_cond_neg and (has_handshake or bool(re.search(r"\{[^{}]*,\s*1'b0\s*\}", clean))))
    )
    if is_iter_div_shape:
        _add("iterative_radix_div")

    # 7. Pipelined wide adder (skip if design is primarily a shift/negate handshake loop or multi-array memory)
    if seq and "pipeline_adder" in opps and not is_iter_div_shape and not has_multi_array:
        _add("pipelined_wide_adder")

    # 9. Generic arithmetic / partial products / multipliers
    if ({"mux_mul_bank", "partial_product_tree"} & opps) or "$mul" in cells or not matched:
        _add("generic_eqsat_mul")

    return [_CARD_BY_ID[cid] for cid in matched[:max_cards]]


def format_playbook_for_prompt(hints: list[dict]) -> str:
    """Render matched playbook cards in a compact token-lean format for prompts."""
    if not hints:
        return ""
    lines = ["MATCHED PLAYBOOK HINTS (re-verify & re-measure; never assume gains):"]
    for h in hints:
        lines.append(
            f"- [{h['id']}] {h['strategy']} GUARD: {h['guard']} AVOID: {h['anti_pattern']}"
        )
    return "\n".join(lines)
