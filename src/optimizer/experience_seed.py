"""Offline Dr. RTL-inspired experience & anti-pattern extractor (0 LLM API calls).

Mines existing local run archives (`report.json` + prior `rtl_skills.sqlite3`) into a
four-tier (`high` / `medium` / `low` / `do_not_use`) SQLite Skill Store and readable
Markdown catalog. Supports `--exclude-families` for leak-free OOD ablation.
"""

import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3

from src.config import OUTPUT_DIR, WORKSPACE_ROOT
from src.optimizer.experience import ExperienceStore, Skill, fingerprint, structural_features
from src.optimizer.reflector import classify_failure


# Concise, design-independent strategy descriptions + intrinsic tags for verified local transform labels.
RULE_DESCRIPTIONS = {
    "share-borrow-compare": (
        ("mux_arith", "subtract", "compare", "add"),
        "Compute both magnitudes in parallel and reuse the widened difference's borrow and an equality check.",
        "A sign-controlled add/subtract path whose strict greater-than comparison selects the output sign.",
    ),
    "share-carry-borrow": (
        ("mux_arith", "subtract", "compare", "add"),
        "Share carry and borrow propagation using the operand XOR and bypass fully propagating groups.",
        "Unsigned magnitude addition for opposite signs, subtraction for equal signs, verified sign routing.",
    ),
    "shared-shift-decode": (
        ("mux", "shift"),
        "Decode two shift bits once and reuse upper selections across logical right-shift output banks.",
        "Fixed-width unsigned zero-filling logical right shifter with no explicit don't-cares.",
    ),
    "shift-stage-order": (
        ("mux", "shift"),
        "Order variable barrel-shifter mux stages from smallest shift amount (1,2,4) upward to shorten mux decoding.",
        "Multi-stage fixed-width logical shifter controlled by binary shift bits.",
    ),
    "addsub-mux-share": (
        ("add", "subtract", "mux_arith"),
        "Fuse mutually exclusive add and subtract branches into one shared adder `a + (sub ? ~b : b) + sub`.",
        "Combinational datapath with mutually exclusive add/sub operations sharing an operand.",
    ),
    "hybrid-cmp-sub": (
        ("compare", "subtract"),
        "Use carry/borrow-aware prefix subtraction trees to replace redundant compare-and-subtract chains.",
        "Iterative or chained unsigned compare-and-subtract blocks (e.g., dividers, GCD).",
    ),
    "sklansky-arith": (
        ("add", "compare"),
        "Restructure cascaded additions/comparisons with a balanced Sklansky parallel-prefix carry tree.",
        "Wide carry chains or cascaded add/compare logic with depth slack.",
    ),
    "sklansky-level-opt": (
        ("add", "compare"),
        "Re-optimize prefix carry tree levels under strict depth budget to trim area without increasing logic depth.",
        "Datapath with parallel-prefix arithmetic where depth is near the limit.",
    ),
    "natural-counter-wrap": (
        ("compare", "register", "counter_wrap"),
        "Drop explicit max-count reset branches on 2^k counters so binary rollover happens naturally.",
        "Synchronous counter of width k wrapping at 2^k - 1 on every enable tick.",
    ),
    "compact-msb-pointer": (
        ("compare", "register"),
        "Decode empty/full flags directly from MSB or zero-check of a 2^k stack/FIFO pointer instead of full equality.",
        "Power-of-two depth FIFO/LIFO pointer with mutually exclusive push/pop updates.",
    ),
    "pipeline-partial-sums": (
        ("add", "register", "pipeline_regs"),
        "Precompute partial sums before pipeline registers to shrink cross-stage register widths and balance depth.",
        "Multi-stage pipelined multi-operand adder preserving exact reset, enable, and cycle latency.",
    ),
    "conditional-negate": (
        ("add", "mux", "mux_arith"),
        "Replace muxed two's-complement negate `s ? (~x + 1) : x` with prefix XOR `x[k] ^ (s & |x[k-1:0])`.",
        "Conditional negation or absolute-value conversion with fixed operand width.",
    ),
    "native-multiplier": (
        ("add", "shift"),
        "Collapse expanded shift-add partial products back into a native zero-guarded multiplier operator.",
        "Combinational unsigned partial-product tree with verified bit weights and 4-state safety.",
    ),
    "xsafe-deepsyn": (
        ("mux", "multi_shift"),
        "Apply 2-state isolated AIG rewriting/balancing while quarantining explicit x/z output cones.",
        "Combinational or sequential logic with 2-state core cones and optional explicit x outputs.",
    ),
    "xsafe-level-aig": (
        ("mux", "multi_shift"),
        "Perform depth-constrained AIG level optimization on isolated 2-state logic cones.",
        "Designs already near minimum depth where extra gate-level area remains.",
    ),
    "xsafe-share": (
        ("compare", "subtract", "shift"),
        "Apply X-safe SAT-aware gate sharing on isolated 2-state subcircuits.",
        "Large combinational cones with repeated subexpressions and strict 4-state preservation.",
    ),
    "run_round_plan": (
        ("mux", "add", "explicit_x"),
        "Factor rounding advance/up, decouple bit-0 tie logic from bit-1 carry, and tune prefix skip taps + AOI bits.",
        "Combinational IEEE-style rounding incrementer preserving exact illegal-mode x propagation.",
    ),
    "run_comb_div_plan": (
        ("compare", "subtract", "mux_arith"),
        "Share inverted divisor ~B across stages, reuse subtracter delta as carry-MUX select, split strict compare (STA vs ABC split differs).",
        "Combinational unsigned restoring shift-subtract divider preserving div-by-zero and strict > semantics.",
    ),
    "run_radix_div_plan": (
        ("register", "add", "mux_arith"),
        "Replace saved operand buses with 2 sign FFs, drop redundant NEG_DIVISOR MSB, derive start_cnt=|cnt, split cycle enables, keep 4-state res_valid mux.",
        "Iterative radix-2 signed/unsigned divider with valid/ready handshake; verify with inductive state-relation proof.",
    ),
    "run_accum_plan": (
        ("register", "add", "counter_wrap"),
        "Use compact 3-bit phase state encoding, remove dead duplicate regs, tune ungated_p, skip_group, and CMOS g=g&p absorption (absorb_gp).",
        "Multi-cycle gated unsigned accumulator preserving async reset, bubbles, and output hold.",
    ),
    "run_stack_plan": (
        ("register", "compare", "explicit_x"),
        "Encode shallow LIFO occupancy as monotonic thermometer levels with tunable slot polarity inv_mask and pop-clear elision.",
        "Shallow power-of-two LIFO preserving EN-gated reset, FULL hold across reset, and invalid-read X; prove via state relation.",
    ),
    "run_pipe_adder_plan": (
        ("register", "add", "pipeline_regs"),
        "Split wide pipelined adder into reset-free DFF_X1 chunk partial sums with gated result_q; compare kogge_keep/block_skip/kogge_stone and OR carry-out.",
        "Multi-stage pipelined wide adder preserving cycle latency, valid/bubbles, reset, and non-default parameter overrides.",
    ),
    "run_carry_borrow_plan": (
        ("mux_arith", "subtract", "compare", "add"),
        "Compare shared carry/borrow (skip geometry + polarity tuned per evaluator) against parallel widened borrow; add mux_sign and start_at_first.",
        "Conditional unsigned magnitude add/sub with verified tie-to-second-operand and zero-sign rules.",
    ),
    "speculative-late-inc": (
        ("mux", "add"),
        "Precompute group all-ones propagate flags before a late-arriving rounding/carry-in bit.",
        "Combinational incrementer where cin arrives late relative to the wide operand.",
    ),
    "late-cin-prefix-inc": (
        ("mux", "add"),
        "Restructure late-carry-in incrementer using parallel-prefix propagate trees.",
        "Combinational incrementer with late carry-in and timing slack.",
    ),
    "cmp-sub-alt-odd": (
        ("compare", "subtract"),
        "Alternate fast prefix and compact native compare-subtract stages to balance depth and area.",
        "Chained unsigned compare-subtract stages (restoring divider or similar).",
    ),
    "mux-mul-share": (
        ("multiply", "mux", "add"),
        "Share common shift-add/multiplier terms across mux-selected constant products.",
        "Muxed constant multiplications sharing common power-of-two factors.",
    ),
}

# Fixed, manually authored baseline skills for Group B of the A/B/C ablation.
MANUAL_FIXED_SKILLS = [
    (
        ("mux", "add", "subtract"),
        "Share a single adder/subtractor across mutually exclusive branches via conditional inversion and carry-in.",
        "Mutually exclusive add/sub branches with matching width.",
    ),
    (
        ("compare", "register"),
        "Use natural binary rollover on 2^k counters and derive boundary flags from pointer bits.",
        "Synchronous power-of-two counters or pointers preserving reset/enable.",
    ),
    (
        ("mux", "shift"),
        "Simplify cascaded mux trees or variable shift stages while keeping exact output width and bit order.",
        "Combinational mux/shift datapaths without changing latency.",
    ),
    (
        ("multiply", "add"),
        "Factor common multipliers or fold partial-product sums only when bit width and signedness match.",
        "Unsigned or matching-signedness fixed-width arithmetic.",
    ),
]


# Distilled pre-L10 general lessons & negative-transfer warnings (strictly design-independent; zero L10 input).
PRE_L10_GENERAL_LESSONS = [
    (
        ("compare", "subtract", "mux_arith"),
        "anti_pattern",
        "NEGATIVE_TRANSFER",
        "Do not transfer sign-magnitude comparator a/~b polarity swapping into shared-divisor restoring dividers (zero/negative gain).",
        "Chained unsigned restoring dividers where divisor B is shared across stages.",
        False,
    ),
    (
        ("register", "add", "mux_arith"),
        "anti_pattern",
        "FORMAL_FAIL",
        "Do not delete the idle/valid guard in iterative dividers; formal induction rejects unguarded remainder updates.",
        "Iterative radix-2 signed/unsigned dividers with valid/ready handshake.",
        True,
    ),
    (
        ("register", "add", "pipeline_regs"),
        "anti_pattern",
        "SIM_FAIL",
        "Inside a generate block wrapping an output port, use an internal reg (`pa_o_en`) plus `assign o_en = pa_o_en` instead of assigning `o_en <=` directly (iverilog rejects net l-values).",
        "Parameterized Verilog generate-wrapped sequential modules verified by iverilog.",
        True,
    ),
    (
        ("mux", "add", "subtract"),
        "skill",
        "",
        "Parameter winners invert across evaluators (plain native STA vs ABC dc2;&dch); always re-measure skip/split/polarity knobs on the active evaluator.",
        "Parameterized arithmetic transforms targeting Nangate45 area+delay.",
        False,
    ),
    (
        ("multiply", "mux", "add"),
        "skill",
        "",
        "When muxing two constant multiples sharing a base, factor `base + sel*(diff<<k)` and test an explicit 3:2 CSA + single CPA seed into Pareto beam search.",
        "Unsigned combinational muxed constant multipliers where no overflow occurs.",
        False,
    ),
]


def _extract_agent_lessons(rep, rp, store, stats, exclude, seen_anti_keys):
    """Mine verified winners and formal/sim anti-patterns from `--backend agent` report.json."""
    top = str(rep.get("top", ""))
    family = _norm_family(rp, top)
    if family in exclude or top.lower() in exclude:
        stats["skipped_excluded"] += 1
        return
    gold_file = rp.parent / "gold.v"
    if not gold_file.is_file():
        return
    base_src = gold_file.read_text(encoding="utf-8-sig")
    design_id = fingerprint(base_src)
    struct_tags = structural_features(base_src)
    base_metrics = rep.get("baseline") or {}
    final_metrics = rep.get("final") or {}
    opt_file = rp.parent / "optimized.v"
    win_label = str(rep.get("winner_label", ""))

    if rep.get("selection") == "verified_candidate" and opt_file.is_file() and final_metrics:
        cand_src = opt_file.read_text(encoding="utf-8-sig")
        matched_key = None
        for a in rep.get("actions") or []:
            res = a.get("result") or {}
            cp = res.get("checkpoint") or res.get("winner") or {}
            if cp.get("label") == win_label:
                if a.get("tool") in RULE_DESCRIPTIONS:
                    matched_key = a["tool"]
                elif a.get("tool") == "run_arith_pass" and a.get("args", {}).get("op") in RULE_DESCRIPTIONS:
                    matched_key = a["args"]["op"]
                elif a.get("tool") == "propose_verilog_rewrite":
                    strat = str(a.get("args", {}).get("hypothesis") or a.get("args", {}).get("rationale") or "").strip()
                    cond = str(a.get("args", {}).get("guard") or "Verify 4-state equivalence and edge cases.").strip()
                    if strat:
                        tags = tuple(sorted(struct_tags))[:4] or ("mux",)
                        store.record(
                            Skill(tags, strat[:200], cond[:140]),
                            design_id, base_src, cand_src, base_metrics, final_metrics, str(rp),
                            source="agent_rewrite", design_family=family, allow_seed=True,
                        )
                        stats["llm_skills"] += 1
                        matched_key = "__recorded__"
                break
        if matched_key is None and win_label.startswith("beam:"):
            # Follow beam winner chain back to the originating tool or propose_verilog_rewrite seed.
            actions = rep.get("actions") or []
            cp_action = {}
            for a in actions:
                res = a.get("result") or {}
                cp = res.get("checkpoint") or res.get("winner") or {}
                if cp.get("id"):
                    cp_action[cp["id"]] = a
            cur_id = win_label.split("->", 1)[0].replace("beam:", "").strip()
            visited = set()
            while cur_id and cur_id not in visited:
                visited.add(cur_id)
                a = cp_action.get(cur_id)
                if not a:
                    break
                if a.get("tool") in RULE_DESCRIPTIONS:
                    matched_key = a["tool"]
                    break
                if a.get("tool") == "run_arith_pass" and a.get("args", {}).get("op") in RULE_DESCRIPTIONS:
                    matched_key = a["args"]["op"]
                    break
                if a.get("tool") == "propose_verilog_rewrite":
                    strat = str(a.get("args", {}).get("hypothesis") or a.get("args", {}).get("rationale") or "").strip()
                    cond = str(a.get("args", {}).get("guard") or "Verify 4-state equivalence and edge cases.").strip()
                    if strat:
                        tags = tuple(sorted(struct_tags))[:4] or ("mux",)
                        store.record(
                            Skill(tags, strat[:200], cond[:140]),
                            design_id, base_src, cand_src, base_metrics, final_metrics, str(rp),
                            source="agent_rewrite", design_family=family, allow_seed=True,
                        )
                        stats["llm_skills"] += 1
                        matched_key = "__recorded__"
                    break
                if a.get("tool") == "run_pareto_beam":
                    chain = str((a.get("result") or {}).get("chain") or "")
                    cur_id = chain.split("->", 1)[0].strip() if chain else ""
                else:
                    break
        if matched_key and matched_key != "__recorded__":
            rule_tags, strat, cond = RULE_DESCRIPTIONS[matched_key]
            merged_tags = tuple(sorted(set(rule_tags) | ({"register"} if "register" in struct_tags else set())))[:4]
            store.record(
                Skill(merged_tags, strat, cond),
                design_id, base_src, cand_src, base_metrics, final_metrics, str(rp),
                source="agent_tool", design_family=family, allow_seed=True,
            )
            stats["rule_skills"] += 1

    # Mine real FORMAL_FAIL / SIM_FAIL anti-patterns from agent rewrites.
    for a in rep.get("actions") or []:
        if a.get("tool") != "propose_verilog_rewrite":
            continue
        res = a.get("result") or {}
        if res.get("verified") is False:
            msg = str(res.get("verify_msg") or "")
            ftag, _ = classify_failure(msg)
            avoid, cond = _extract_anti_pattern_text(ftag, top, msg)
            if not avoid:
                continue
            akey = (family, ftag, avoid)
            if akey in seen_anti_keys:
                continue
            seen_anti_keys.add(akey)
            store.record_anti_pattern(
                tuple(sorted(struct_tags))[:4] or ("mux",),
                avoid, cond, design_id, ftag, f"{rp.name}:agent_rw:T{a.get('turn')}",
                sequential=("register" in struct_tags), source="agent_archive", design_family=family,
            )
            stats["anti_patterns"] += 1


def _extract_anti_pattern_text(failure_tag, top, message):
    msg = str(message or "")
    if failure_tag == "UNINTENDED_X":
        return (
            "Avoid out-of-range bit/part selects (e.g. `sum_ext[N]` on `[N-1:0]`) or undriven wires that create unintended `1'bx`.",
            "Always verify wire MSB index equals width-1 when reading carry-out bits.",
        )
    if failure_tag == "FOUR_STATE_X":
        return (
            "Do not fold explicit `1'bx`/`'hx` default or unused-branch outputs to 0/1 during simplification.",
            "Designs where reference outputs emit explicit x/z on invalid modes or reset edges.",
        )
    if failure_tag == "RESET_OR_CLOCK":
        return (
            "Never alter reset polarity (sync vs async), reset values, or pipeline stage count/handshake timing.",
            "Sequential FSMs, accumulators, and pipelined datapaths.",
        )
    if "overflow" in msg.lower() or "fixed_point_subtractor" in top:
        return (
            "When replacing sign-magnitude subtractors, verify equal-magnitude and opposite-sign zero-result sign rules.",
            "Sign-magnitude or fixed-point arithmetic with special zero-sign handling.",
        )
    if "div" in top:
        return (
            "Do not modify iterative/combinational divider shift, sign-restore, or initialization indices without checking t=0 cases.",
            "Restoring, non-restoring, or radix-2 division circuits.",
        )
    if "adder_64bit" in top or "pipe" in top:
        return (
            "Preserve carry register alignment across every pipeline stage so intermediate carries match exact cycle latency.",
            "Multi-stage pipelined wide adders with valid/enable chaining.",
        )
    return None, None


def _norm_family(report_path, top):
    parts = [p.lower() for p in report_path.parts]
    for p in parts:
        if p.startswith("case") and p[4:].isdigit():
            return top.lower()
    return top.lower()


def build_seed_store(archives, out_db, *, prior_skill_dbs=(), exclude_families=(), catalog_path=None):
    exclude = {x.strip().lower() for x in exclude_families if x.strip()}
    out_db = Path(out_db)
    if out_db.exists():
        out_db.unlink()
    store = ExperienceStore(out_db)

    stats = {"rule_skills": 0, "llm_skills": 0, "anti_patterns": 0, "skipped_excluded": 0}
    seen_anti_keys = set()

    for arch in archives:
        root = Path(arch)
        if not root.exists():
            continue
        for rp in sorted(root.rglob("report.json")):
            try:
                rep = json.loads(rp.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if "actions" in rep and "rounds" not in rep:
                _extract_agent_lessons(rep, rp, store, stats, exclude, seen_anti_keys)
                continue
            top = str(rep.get("top", ""))
            family = _norm_family(rp, top)
            if family in exclude or top.lower() in exclude:
                stats["skipped_excluded"] += 1
                continue
            baseline_file = rp.parent / "baseline.v"
            if not baseline_file.is_file():
                continue
            base_src = baseline_file.read_text(encoding="utf-8-sig")
            design_id = fingerprint(base_src)
            struct_tags = structural_features(base_src)
            base_metrics = rep.get("baseline") or {}
            prev_metrics = dict(base_metrics)
            prev_src = base_src

            for r in rep.get("rounds", []):
                src_label = str(r.get("source", ""))
                cand_rel = r.get("candidate")
                cand_file = (rp.parent / cand_rel) if cand_rel else None
                if r.get("verified") and r.get("accepted") and r.get("metrics"):
                    if src_label in RULE_DESCRIPTIONS and cand_file and cand_file.is_file():
                        rule_tags, strat, cond = RULE_DESCRIPTIONS[src_label]
                        cand_src = cand_file.read_text(encoding="utf-8-sig")
                        if "register" in struct_tags and "register" not in rule_tags:
                            merged_tags = tuple(sorted(set(rule_tags) | {"register"}))
                        else:
                            merged_tags = rule_tags
                        skill = Skill(merged_tags[:4], strat, cond)
                        before_m = r.get("parent_metrics") or prev_metrics
                        store.record(
                            skill, design_id, prev_src, cand_src,
                            before_m, r["metrics"], str(rp),
                            source="offline_seed", design_family=family,
                            struct_tags=None,
                        )
                        stats["rule_skills"] += 1
                        prev_metrics = dict(r["metrics"])
                        if not src_label.startswith("xsafe-"):
                            prev_src = cand_src
                elif not r.get("verified") and "skipped SEC" not in str(r.get("message", "")) and (
                    src_label in ("deepseek",) or src_label.startswith("llm-")
                ):
                    msg = str(r.get("message", ""))
                    if "Repeated RTL" in msg or "token budget" in msg.lower():
                        continue
                    ftag, _ = classify_failure(msg)
                    avoid, cond = _extract_anti_pattern_text(ftag, top, msg)
                    if not avoid:
                        continue
                    akey = (family, ftag, avoid)
                    if akey in seen_anti_keys:
                        continue
                    seen_anti_keys.add(akey)
                    anti_tags = tuple(sorted(struct_tags - {"multiply"})) if "adder_64bit" in top else tuple(sorted(struct_tags))
                    store.record_anti_pattern(
                        anti_tags[:4],
                        avoid,
                        cond,
                        design_id,
                        ftag,
                        f"{rp.name}:{src_label}:R{r.get('round')}",
                        sequential=("register" in struct_tags),
                        source="offline_seed",
                        design_family=family,
                    )
                    stats["anti_patterns"] += 1

    # Import previously tool-verified LLM skills from prior SQLite stores (mapping design hashes -> families)
    hash_to_family = {}
    for arch in archives:
        root = Path(arch)
        if not root.exists():
            continue
        for rp in sorted(root.rglob("report.json")):
            bf = rp.parent / "baseline.v"
            if bf.is_file():
                try:
                    rep = json.loads(rp.read_text(encoding="utf-8"))
                    hash_to_family[fingerprint(bf.read_text(encoding="utf-8-sig"))] = str(rep.get("top", "")).lower()
                except (OSError, ValueError):
                    pass

    for pdb in prior_skill_dbs:
        p = Path(pdb)
        if not p.is_file():
            continue
        with closing(sqlite3.connect(p)) as src_db:
            rows = src_db.execute("""
                SELECT design, sequential, parent, candidate, tags, strategy, conditions,
                       area_before, area_after, depth_before, depth_after, evidence
                FROM rtl_experience
            """).fetchall()
        for row in rows:
            design, seq, parent_h, cand_h, tags_csv, strat, cond, ab, aa, db_, da, ev = row
            fam = hash_to_family.get(design, "")
            if fam in exclude:
                stats["skipped_excluded"] += 1
                continue
            tags = tuple(sorted(set(t for t in tags_csv.split(",") if t)))
            skill = Skill(tags, strat, cond)
            # Reconstruct minimal parent snippet for register classification inside record()
            fake_parent = f"// seed {parent_h}\n" + ("always @(posedge clk) q <= d;\n" if seq else "")
            fake_cand = f"// seed {cand_h}\n"
            store.record(
                skill, design, fake_parent, fake_cand,
                {"area": ab, "depth": db_}, {"area": aa, "depth": da}, ev,
                source="llm_seed", design_family=fam, struct_tags=tags, allow_seed=True,
            )
            stats["llm_skills"] += 1

    # Seed distilled pre-L10 general lessons & negative-transfer anti-patterns.
    for tags, kind, ftag, text, cond, seq in PRE_L10_GENERAL_LESSONS:
        if kind == "anti_pattern":
            akey = ("pre_l10", ftag, text)
            if akey not in seen_anti_keys:
                seen_anti_keys.add(akey)
                store.record_anti_pattern(
                    tags, text, cond, "pre_l10_lesson", ftag, "pre_l10_playbook",
                    sequential=seq, source="pre_l10_playbook", design_family="",
                )
                stats["anti_patterns"] += 1
        else:
            fake_parent = ("always @(posedge clk) q <= d;\n" if seq else "") + "// pre-l10 lesson"
            store.record(
                Skill(tags, text, cond), "pre_l10_lesson", fake_parent, "// pre-l10",
                {"area": 100.0, "depth": 10}, {"area": 95.0, "depth": 10}, "pre_l10_playbook",
                source="pre_l10_playbook", design_family="", struct_tags=tags, allow_seed=True,
            )
            stats["llm_skills"] += 1

    if catalog_path:
        export_catalog(store, catalog_path)
    return store, stats


def build_manual_fixed_store(out_db):
    out_db = Path(out_db)
    if out_db.exists():
        out_db.unlink()
    store = ExperienceStore(out_db)
    for idx, (tags, strat, cond) in enumerate(MANUAL_FIXED_SKILLS, start=1):
        seq = "register" in tags
        fake_parent = f"// manual {idx}\n" + ("always @(posedge clk) q <= d;\n" if seq else "")
        store.record(
            Skill(tuple(sorted(tags)), strat, cond),
            f"manual_seed_{idx}", fake_parent, f"// manual_cand_{idx}\n",
            {"area": 100.0, "depth": 10}, {"area": 95.0, "depth": 10}, "manual_fixed",
            source="manual_fixed", design_family=f"manual_{idx}", struct_tags=tags, allow_seed=True,
        )
    return store


def export_catalog(store, out_md):
    out_md = Path(out_md)
    out_md.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(store.path)) as db:
        rows = db.execute("""
            SELECT id, kind, confidence, sequential, tags, strategy, conditions,
                   support_designs, applied_wins, applied_fails, area_before, area_after,
                   depth_before, depth_after, failure_tag, design_family, source
            FROM rtl_experience
            ORDER BY
                CASE confidence WHEN 'high' THEN 0 WHEN 'medium' THEN 1 WHEN 'low' THEN 2 ELSE 3 END,
                support_designs DESC, id ASC
        """).fetchall()
    groups = {"high": [], "medium": [], "low": [], "do_not_use": []}
    for r in rows:
        groups.setdefault(r[2], []).append(r)

    lines = [
        "# RTL Optimization Skill Library Catalog (Offline Extracted)",
        "",
        f"Database: `{store.path.as_posix()}` | Summary: `{store.summary()}`",
        "",
    ]
    titles = [
        ("high", "High-Confidence Skills (≥3 independent proofs)"),
        ("medium", "Medium-Confidence Skills (2 independent proofs)"),
        ("low", "Low-Confidence Skills (1 verified proof)"),
        ("do_not_use", "Do Not Use / Anti-Patterns (tool-verified failures)"),
    ]
    for key, title in titles:
        items = groups.get(key, [])
        lines.append(f"## {title} ({len(items)})")
        lines.append("")
        if not items:
            lines.append("_None yet._")
            lines.append("")
            continue
        if key == "do_not_use":
            lines.append("| Failure Tag | Seq | Family | Tags | Avoid Rule | Conditions |")
            lines.append("| :--- | :---: | :--- | :--- | :--- | :--- |")
            for r in items:
                lines.append(f"| `{r[14]}` | {'Y' if r[3] else 'N'} | `{r[15]}` | `{r[4]}` | {r[5]} | {r[6]} |")
        else:
            lines.append("| Tier | Seq | Source | Family | Support | ΔArea | ΔDepth | Tags | Strategy |")
            lines.append("| :---: | :---: | :--- | :--- | :---: | ---: | ---: | :--- | :--- |")
            for r in items:
                ab, aa, db_, da = r[10], r[11], r[12], r[13]
                d_area = f"{100.0 * (aa - ab) / ab:+.2f}%" if ab > 0 else "n/a"
                d_depth = f"{da - db_:+d}"
                lines.append(
                    f"| `{r[2]}` | {'Y' if r[3] else 'N'} | `{r[16]}` | `{r[15]}` | {r[7]} | "
                    f"{d_area} | {d_depth} | `{r[4]}` | {r[5]} |"
                )
        lines.append("")
    out_md.write_text("\n".join(lines), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--archive", type=Path, action="append",
        default=[
            OUTPUT_DIR / "rtlscout_final",
            OUTPUT_DIR / "deepseek_v41_1214_run",
            OUTPUT_DIR / "deepseek_v41_1214_pure",
        ],
    )
    parser.add_argument(
        "--prior-db", type=Path, action="append",
        default=[OUTPUT_DIR / "deepseek_v41_1214_pure" / "rtl_skills.sqlite3"],
    )
    parser.add_argument(
        "--exclude-family", action="append",
        default=["TopModule", "mult8", "addsubz", "gcd", "mac8", "mux2to1v", "popcount3"],
        help="Exclude design families so OOD ablation stays leak-free",
    )
    parser.add_argument("--out-db", type=Path, default=OUTPUT_DIR / "skill_library" / "seed_skills.sqlite3")
    parser.add_argument("--manual-db", type=Path, default=OUTPUT_DIR / "skill_library" / "manual_fixed_skills.sqlite3")
    parser.add_argument("--catalog", type=Path, default=OUTPUT_DIR / "skill_library" / "skills_catalog.md")
    args = parser.parse_args()

    store, stats = build_seed_store(
        args.archive, args.out_db,
        prior_skill_dbs=args.prior_db,
        exclude_families=args.exclude_family,
        catalog_path=args.catalog,
    )
    manual = build_manual_fixed_store(args.manual_db)
    print(json.dumps({
        "seed_db": str(args.out_db),
        "catalog": str(args.catalog),
        "manual_db": str(args.manual_db),
        "stats": stats,
        "seed_summary": store.summary(),
        "manual_summary": manual.summary(),
        "workspace_root": str(WORKSPACE_ROOT),
    }, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
