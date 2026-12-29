"""Compact, tool-grounded RTL optimization prompt builder (RTLScout + Dr. RTL)."""

import re

from src.utils.verilog_helper import uncomment


def _detect_pattern_skills(clean_rtl, is_seq):
    """Select concise Dr.RTL / RTLScout pattern-strategy hints matched to the code."""
    hints = []
    if re.search(r"[+-].*[+-]|<.*-|>\s*\w+.*\+", clean_rtl, re.S):
        hints.append(
            "Share adders/subtractors across mutually exclusive branches (`a + (sub ? ~b : b) + sub`) "
            "and derive unsigned comparisons from subtraction carry/borrow instead of duplicate comparators."
        )
    if re.search(r"\b1'bx\b|\b\d+'[bhdx][xz]\b", clean_rtl, re.I):
        hints.append(
            "CRITICAL 4-STATE RULE: Preserve exact `x` (`1'bx`/`'hx`) outputs on default/unused branches "
            "so formal 4-state equivalence (`===`) holds bit-for-bit."
        )
    if re.search(r"\b(?:reg|logic)\s*\[[^]]+\]\s*\w+\s*\[\s*0\s*:\s*\d+\s*\]", clean_rtl):
        hints.append(
            "On shallow pointer-based stacks/buffers, consider occupancy flags directly gating read/write slots; "
            "check reset-when-disabled, flag hold on reset, pop-hold, and invalid-read X before dropping slot clears."
        )
    if is_seq:
        hints.append(
            "Preserve reset polarity (sync vs async), clock edge, valid/ready handshakes, idle guards, and exact cycle latency. "
            "Eliminate unread/duplicate register bits, redundant counter wrap branches on 2^k counters, and split shift/hold/writeback enables; "
            "for multi-chunk pipelined adders, pipeline partial sums + aligned propagate flags."
        )
    else:
        hints.append(
            "Flatten priority mux chains, share mux-arm arithmetic `(sel ? a : c) op (sel ? b : d)`, "
            "separate bit-0 rounding tie decisions from upper carry-in, and use parallel-prefix / tree reductions on wide carry or AND/OR chains."
        )
    hints.append(
        "Before editing, confirm which signals control each output and preserve boundary cases (ties, zero, overflow, div-by-zero, reset)."
    )
    return " ".join(hints)


def format_critical_path(critical_path):
    if not critical_path or (not critical_path.get("depth") and critical_path.get("delay_ps") is None):
        return ""
    if critical_path.get("delay_ps") is not None:
        sta_gates = " -> ".join(critical_path.get("sta_path", [])[:6]) or " -> ".join(critical_path.get("gates", [])[:6])
        sp = critical_path.get("start_point") or critical_path.get("startpoint")
        ep = critical_path.get("end_point") or critical_path.get("endpoint")
        return (
            f"\nPost-map timing (ABC stime): comb_cells={critical_path.get('comb_cells')}, "
            f"seq_ffs={critical_path.get('seq_cells')}, delay_ps={critical_path['delay_ps']:.2f}ps, "
            f"depth={critical_path.get('depth')}, critical_path: {sp} -> [{sta_gates}] -> {ep}."
        )
    gates = " -> ".join(critical_path.get("gates", [])[:6])
    return (
        f"\nPost-map timing: comb_cells={critical_path.get('comb_cells')}, "
        f"seq_ffs={critical_path.get('seq_cells')}, critical_path(depth={critical_path['depth']}): "
        f"{critical_path.get('startpoint')} -> [{gates}] -> {critical_path.get('endpoint')}."
    )


def build_expert_rtl_prompt(rtl_source, top_module, circuit_type="auto",
                            target_objective="area_and_delay", critical_path=None,
                            repair_mode=False):
    clean = uncomment(rtl_source)
    seq = circuit_type == "sequential" or (
        circuit_type == "auto" and bool(re.search(r"\b(posedge|negedge)\b", clean))
    )
    has_sta = bool(critical_path and critical_path.get("delay_ps") is not None)
    if has_sta:
        obj_desc = {
            "area": "minimum full Nangate45 cell area (including FFs) while keeping real critical-path delay_ps <= baseline",
            "delay": "minimum real critical-path delay_ps (ABC stime Liberty timing, avoiding slow/high-fanout gates) while keeping area <= baseline",
            "area_and_delay": "joint full Nangate45 area incl. FFs (weight 0.5) and real Liberty critical-path delay_ps (weight 0.3) without worsening either",
        }.get(target_objective, target_objective)
    else:
        obj_desc = {
            "area": "minimum Nangate45 cell area while keeping combinational depth <= baseline",
            "delay": "minimum combinational logic depth while keeping area <= baseline",
            "area_and_delay": "joint Nangate45 area (weight 0.5) and combinational depth (weight 0.3) without worsening either",
        }.get(target_objective, target_objective)

    skills = _detect_pattern_skills(clean, seq)
    cp_line = format_critical_path(critical_path)
    line_count = len(rtl_source.splitlines())
    if repair_mode and line_count >= 35:
        out_rule = (
            "Return EITHER exact `<<<<<<< SEARCH\\n...\\n=======\\n...\\n>>>>>>> REPLACE` patch block(s) "
            "against the code to edit, OR one complete Verilog module block; no prose or simulation constructs."
        )
    else:
        out_rule = (
            "Return ONLY one complete Verilog code block including any helper modules; "
            "no testbench, assertions, `include, or simulation tasks."
        )
    return (
        f"Optimize synthesizable Verilog top `{top_module}` for {obj_desc}. "
        f"{skills} "
        "Keep module name, all ports, port order, bit widths, signedness, and parameters identical. "
        f"{out_rule}"
        f"{cp_line}\n"
        + rtl_source.strip()
    )
