"""Parameterized strategy executor for Structure-Guided RTL Optimization (Phase 21).

Executes structured JSON `arch_plan` policies on RTLIL word-level structures (starting with
`cmp_sub_chain` borrow reuse without redundant `$ne` comparators on `lt`/`ge` ops).
"""

import copy
import json
from pathlib import Path
import re

from src.optimizer.rtlil_arith import (
    PrefixBuilder,
    _KEEP_UNDEFINED,
    _elaborate,
    _wrap_parameterized_netlist,
)
from src.optimizer.structure_analyzer import analyze_rtlil_doc, find_cmp_sub_stages
from src.tools.yosys_runner import run_yosys
from src.utils.verilog_helper import uncomment


_EXPLICIT_XZ = re.compile(r"\b\d*'[bBhHdD][0-9a-fA-F_]*[xXzZ]|\bcase[xz]\b")


def _has_explicit_xz(source):
    return bool(_EXPLICIT_XZ.search(uncomment(source)))


NAMED_CMP_SUB_PLANS = {
    "cmp-sub-alt-odd": {"name": "alt_odd_native", "default_arch": "alt_odd"},
    "cmp-sub-all-sklansky": {"name": "all_sklansky", "default_arch": "sklansky"},
    "cmp-sub-all-native": {"name": "all_native", "default_arch": "native"},
    "cmp-sub-late-sklansky": {
        "name": "late_sklansky_20",
        "default_arch": "native",
        "sklansky_depth_threshold": 0.8,
    },
}


DEFAULT_CMP_SUB_PLANS = [
    {"name": "all_native", "default_arch": "native"},
    {"name": "all_sklansky", "default_arch": "sklansky"},
    {"name": "alt_even_native", "default_arch": "alt_even"},
    {"name": "alt_odd_native", "default_arch": "alt_odd"},
    {"name": "late_sklansky_30", "default_arch": "native", "sklansky_depth_threshold": 0.7},
    {"name": "late_sklansky_50", "default_arch": "native", "sklansky_depth_threshold": 0.5},
    {"name": "early_sklansky_50", "default_arch": "native", "early_sklansky_threshold": 0.5},
    {"name": "wide_sklansky", "default_arch": "native", "sklansky_width_threshold": 12},
]


def _pick_arch(stage, plan):
    """Resolve one stage's architecture ('native' | 'sklansky' | 'keep') from a JSON plan."""
    idx = stage["stage"]
    per_stage = plan.get("per_stage")
    if isinstance(per_stage, list) and idx < len(per_stage) and per_stage[idx] in ("native", "sklansky", "keep"):
        return per_stage[idx]
    if isinstance(per_stage, dict):
        key = str(idx)
        if key in per_stage and per_stage[key] in ("native", "sklansky", "keep"):
            return per_stage[key]

    if "sklansky_depth_threshold" in plan and stage["depth_ratio"] >= float(plan["sklansky_depth_threshold"]):
        return "sklansky"
    if "early_sklansky_threshold" in plan and stage["depth_ratio"] <= float(plan["early_sklansky_threshold"]):
        return "sklansky"
    if "sklansky_width_threshold" in plan and stage["width"] >= int(plan["sklansky_width_threshold"]):
        return "sklansky"

    default = plan.get("default_arch", "native")
    if default == "alt_even":
        return "native" if idx % 2 == 0 else "sklansky"
    if default == "alt_odd":
        return "sklansky" if idx % 2 == 0 else "native"
    return default if default in ("native", "sklansky", "keep") else "native"


def apply_cmp_sub_plan(doc, top, plan, *, min_stages=1, allow_redundant_neq=False):
    """Fuse unsigned compare-subtract stages according to a structured JSON `plan`.

    Key fix over fixed `apply_hybrid_cmp_sub`:
    - Processes stages in topological order (not arbitrary dict order).
    - In the `native` branch, skips `$ne` completely when `mode in ('lt', 'ge')` because
      the (W+1)-bit borrow bit directly encodes `<` and `>=`!
    """
    stages = find_cmp_sub_stages(doc, top)
    if len(stages) < min_stages:
        return False, {"stages": 0, "native": 0, "sklansky": 0, "kept": 0, "neq_saved": 0}

    mod = doc["modules"][top]
    pb = PrefixBuilder(mod)
    stats = {"stages": len(stages), "native": 0, "sklansky": 0, "kept": 0, "neq_saved": 0}
    changed = False

    for st in stages:
        arch = _pick_arch(st, plan)
        if arch == "keep":
            stats["kept"] += 1
            continue
        cname = st["cmp_cell"]
        if cname not in mod["cells"]:
            continue
        cell = mod["cells"][cname]
        cy = cell["connections"]["Y"]
        a_sub, b_sub = list(st["key"][0]), list(st["key"][1])
        mode = st["mode"]
        w = st["width"]

        if arch == "native":
            dy = [pb.new_bit() for _ in range(w + 1)]
            mod["cells"][f"$sp_sub_{next(pb.ids)}"] = {
                "hide_name": 1, "type": "$sub",
                "parameters": {"A_SIGNED": 0, "B_SIGNED": 0, "A_WIDTH": w + 1, "B_WIDTH": w + 1, "Y_WIDTH": w + 1},
                "attributes": {}, "port_directions": {"A": "input", "B": "input", "Y": "output"},
                "connections": {"A": a_sub + ["0"], "B": b_sub + ["0"], "Y": dy},
            }
            borrow = dy[w]
            diff = dy[:w]
            if mode == "lt" and not allow_redundant_neq:
                cmp_bit = borrow
                stats["neq_saved"] += 1
            elif mode == "ge" and not allow_redundant_neq:
                cmp_bit = pb.NOT(borrow)
                stats["neq_saved"] += 1
            else:
                ge_bit = pb.NOT(borrow)
                neq = pb.new_bit()
                mod["cells"][f"$sp_neq_{next(pb.ids)}"] = {
                    "hide_name": 1, "type": "$ne",
                    "parameters": {"A_SIGNED": 0, "B_SIGNED": 0, "A_WIDTH": w, "B_WIDTH": w, "Y_WIDTH": 1},
                    "attributes": {}, "port_directions": {"A": "input", "B": "input", "Y": "output"},
                    "connections": {"A": a_sub, "B": b_sub, "Y": [neq]},
                }
                gt_bit = pb.AND(ge_bit, neq)
                cmp_bit = {"gt": gt_bit, "le": pb.NOT(gt_bit), "ge": ge_bit, "lt": borrow}[mode]
            stats["native"] += 1
            sub_msb = borrow
        else:
            not_b = [pb.NOT(bit) for bit in b_sub]
            p0 = [pb.XOR(a_sub[i], not_b[i]) for i in range(w)]
            g0 = [pb.AND(a_sub[i], not_b[i]) for i in range(w)]
            g_zero, p_zero = pb.sklansky_gp(g0, p0)
            gt_bit = g_zero[w - 1]
            ge_bit = pb.OR(g_zero[w - 1], p_zero[w - 1])
            diff = [pb.XOR(p0[i], "1" if i == 0 else pb.OR(g_zero[i - 1], p_zero[i - 1])) for i in range(w)]
            cmp_bit = {"gt": gt_bit, "le": pb.NOT(gt_bit), "ge": ge_bit, "lt": pb.NOT(ge_bit)}[mode]
            stats["sklansky"] += 1
            sub_msb = pb.NOT(ge_bit)

        pb.assign_bus(cname, [cmp_bit] + ["0"] * (len(cy) - 1), cy)
        for sname in st["sub_cells"]:
            sc = mod["cells"].get(sname)
            if sc is None:
                continue
            sy = sc["connections"]["Y"]
            pb.assign_bus(sname, [diff[i] if i < w else sub_msb for i in range(len(sy))], sy)
        changed = True

    return changed, stats


def execute_cmp_sub_plan(source_for_elab, original_source, top, plan, work_dir,
                         *, elaboration_cache=None, post_abc=None,
                         allow_redundant_neq=False, min_stages=1, opt_pass=None):
    """Apply a `cmp_sub_chain` plan to source RTL and emit single-module/wrapped Verilog.

    When `opt_pass` is None and the source has no explicit X/Z literals or `casex`/`casez`,
    falls back to `opt -full` if `_KEEP_UNDEFINED` yields <=1 fusible stage (e.g. loop
    temporaries in procedural combinational RTL) and `opt -full` exposes strictly more.
    All emitted candidates still pass full downstream equivalence checks.
    """
    work = Path(work_dir)
    work.mkdir(parents=True, exist_ok=True)
    (work / "input.v").write_text(source_for_elab, encoding="utf-8")
    if opt_pass is not None:
        doc = _elaborate(source_for_elab, top, opt_pass, work, elaboration_cache)
    else:
        doc = _elaborate(source_for_elab, top, _KEEP_UNDEFINED, work, elaboration_cache)
        if not _has_explicit_xz(source_for_elab) and len(find_cmp_sub_stages(doc, top)) <= 1:
            doc_full = _elaborate(source_for_elab, top, "opt -full", work, elaboration_cache)
            if len(find_cmp_sub_stages(doc_full, top)) > len(find_cmp_sub_stages(doc, top)):
                doc = doc_full
    work_doc = copy.deepcopy(doc)
    changed, stats = apply_cmp_sub_plan(
        work_doc, top, plan, min_stages=min_stages, allow_redundant_neq=allow_redundant_neq
    )
    if not changed:
        raise ValueError("No matching cmp_sub_chain stages for plan")
    internal = f"{top}__mapped"
    (work / "opt.json").write_text(json.dumps(work_doc), encoding="utf-8")
    post_cmds = f"{_KEEP_UNDEFINED}\n{post_abc}" if post_abc else _KEEP_UNDEFINED
    run_yosys(
        f"read_json opt.json\n{post_cmds}\nrename {top} {internal}\nwrite_verilog -noattr mapped.v",
        work, name="emit",
    )
    netlist = (work / "mapped.v").read_text(encoding="utf-8")
    code = _wrap_parameterized_netlist(original_source, top, internal, netlist)
    return code, stats, analyze_rtlil_doc(doc, top)
