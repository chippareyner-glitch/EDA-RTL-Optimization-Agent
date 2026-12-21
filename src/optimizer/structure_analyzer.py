"""RTLIL word-level structure analyzer & optimization opportunity miner (Phase 19).

Produces compact, LLM-ready JSON summaries (~200-400 tokens) of high-cost patterns,
per-stage topological depth/width, and timing-slack hints directly from Yosys RTLIL.
"""

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import tempfile

from src.config import OUTPUT_DIR
from src.optimizer.rtlil_arith import (
    SEQ_CELL_RE,
    _KEEP_UNDEFINED,
    _elaborate,
    _is_unsigned,
    _pad_unsigned,
    _tainted_bits,
)
from src.utils.verilog_helper import top_name


def _bit_drivers(mod):
    drivers = {}
    for cname, cell in mod["cells"].items():
        if SEQ_CELL_RE.fullmatch(cell["type"]):
            continue
        pdirs = cell.get("port_directions", {})
        for port, bits in cell.get("connections", {}).items():
            if pdirs.get(port) == "output":
                for b in bits:
                    if isinstance(b, int):
                        drivers[b] = cname
    return drivers


def _cell_topo_depths(mod):
    """Compute combinational DAG depth of every cell from primary inputs and FF outputs."""
    drivers = _bit_drivers(mod)
    memo = {}
    visiting = set()

    def depth(cname):
        if cname in memo:
            return memo[cname]
        if cname in visiting:
            return 0
        cell = mod["cells"].get(cname)
        if not cell or SEQ_CELL_RE.fullmatch(cell["type"]):
            memo[cname] = 0
            return 0
        visiting.add(cname)
        pdirs = cell.get("port_directions", {})
        best = 0
        for port, bits in cell.get("connections", {}).items():
            if pdirs.get(port) == "input":
                for b in bits:
                    if isinstance(b, int) and b in drivers and drivers[b] != cname:
                        d = depth(drivers[b])
                        if d > best:
                            best = d
        visiting.discard(cname)
        memo[cname] = best + 1
        return best + 1

    for cname in mod["cells"]:
        depth(cname)
    return memo


def find_cmp_sub_stages(doc, top):
    """Find unsigned ($lt|$gt|$le|$ge, $sub) pairs in topological order with slack hints."""
    mod = doc["modules"][top]
    tainted = _tainted_bits(mod)
    depths = _cell_topo_depths(mod)
    subs = defaultdict(list)
    for cname, cell in mod["cells"].items():
        if cell["type"] != "$sub" or not _is_unsigned(cell):
            continue
        a, b = cell["connections"]["A"], cell["connections"]["B"]
        if any(bit in tainted for bit in a + b):
            continue
        w = max(len(a), len(b))
        key = (tuple(_pad_unsigned(a, w)), tuple(_pad_unsigned(b, w)))
        subs[key].append((cname, cell))

    raw = []
    used_keys = set()
    for cname, cell in mod["cells"].items():
        if cell["type"] not in ("$lt", "$gt", "$le", "$ge") or not _is_unsigned(cell):
            continue
        ca, cb_in = cell["connections"]["A"], cell["connections"]["B"]
        if any(bit in tainted for bit in ca + cb_in):
            continue
        w = max(len(ca), len(cb_in))
        pa, pb_in = tuple(_pad_unsigned(ca, w)), tuple(_pad_unsigned(cb_in, w))
        if (pb_in, pa) in subs:
            key = (pb_in, pa)
            mode = {"lt": "gt", "gt": "lt", "le": "ge", "ge": "le"}[cell["type"][1:]]
            swapped = True
        elif (pa, pb_in) in subs:
            key = (pa, pb_in)
            mode = cell["type"][1:]
            swapped = False
        else:
            continue
        if key in used_keys:
            continue
        used_keys.add(key)
        sub_names = [s[0] for s in subs[key]]
        stage_depth = max([depths.get(cname, 1)] + [depths.get(sn, 1) for sn in sub_names])
        raw.append({
            "cmp_cell": cname,
            "sub_cells": sub_names,
            "key": key,
            "mode": mode,
            "swapped": swapped,
            "width": w,
            "needs_neq": mode in ("gt", "le"),
            "topo_depth": stage_depth,
        })

    raw.sort(key=lambda item: (item["topo_depth"], item["width"], item["cmp_cell"]))
    max_d = max((item["topo_depth"] for item in raw), default=1)
    min_d = min((item["topo_depth"] for item in raw), default=1)
    span = max(1, max_d - min_d)
    for idx, item in enumerate(raw):
        item["stage"] = idx
        item["depth_ratio"] = round((item["topo_depth"] - min_d) / span, 3) if max_d > min_d else 0.5
        # Rough slack estimate: earlier stages in a long chain have higher downstream slack pressure.
        item["slack_hint"] = "tight" if item["depth_ratio"] >= 0.6 else ("mid" if item["depth_ratio"] >= 0.3 else "loose")
    return raw


def _detect_dup_regs(mod):
    """Detect sequential registers with identical D/CLK/RST/EN connections and widths."""
    groups = defaultdict(list)
    for cname, cell in mod["cells"].items():
        if not SEQ_CELL_RE.fullmatch(cell["type"]):
            continue
        conns = cell.get("connections", {})
        sig = (
            cell["type"],
            tuple(conns.get("CLK", ())),
            tuple(conns.get("ARST", conns.get("SRST", ()))),
            tuple(conns.get("EN", ())),
            tuple(conns.get("D", ())),
        )
        if sig[4]:
            groups[sig].append((cname, len(conns.get("Q", ()))))
    dups = []
    for members in groups.values():
        if len(members) >= 2:
            dups.append({"count": len(members), "width": members[0][1], "cells": [m[0] for m in members]})
    return dups


def analyze_rtlil_doc(doc, top):
    """Return structured opportunity report from an already-elaborated RTLIL JSON doc."""
    mod = doc["modules"][top]
    tainted = _tainted_bits(mod)
    counts = Counter(c["type"] for c in mod["cells"].values())
    cmp_sub = find_cmp_sub_stages(doc, top)
    opportunities = []

    if cmp_sub:
        max_w = max(s["width"] for s in cmp_sub)
        neq_needed = sum(1 for s in cmp_sub if s["needs_neq"])
        opportunities.append({
            "kind": "cmp_sub_chain",
            "stages": len(cmp_sub),
            "widths": sorted({s["width"] for s in cmp_sub}),
            "max_width": max_w,
            "needs_neq_count": neq_needed,
            "modes": dict(Counter(s["mode"] for s in cmp_sub)),
            "stage_summary": [
                {
                    "stage": s["stage"],
                    "w": s["width"],
                    "mode": s["mode"],
                    "depth": s["topo_depth"],
                    "depth_ratio": s["depth_ratio"],
                    "needs_neq": s["needs_neq"],
                }
                for s in (cmp_sub if len(cmp_sub) <= 16 else cmp_sub[:6] + cmp_sub[-6:])
            ],
        })

    if counts["$mul"] >= 2:
        mul_widths = sorted({
            len(c["connections"].get("Y", ()))
            for c in mod["cells"].values() if c["type"] == "$mul"
        })
        opportunities.append({
            "kind": "mux_mul_bank",
            "mul_count": counts["$mul"],
            "mux_count": counts["$mux"] + counts["$pmux"],
            "widths": mul_widths,
        })

    if (counts["$add"] >= 1 and counts["$sub"] >= 1) or (counts["$sub"] >= 1 and counts["$neg"] >= 1):
        opportunities.append({
            "kind": "addsub_branch",
            "add_count": counts["$add"],
            "sub_count": counts["$sub"],
            "neg_count": counts["$neg"],
            "mux_count": counts["$mux"],
        })

    if counts["$and"] >= 4 and counts["$add"] >= 4:
        opportunities.append({
            "kind": "partial_product_tree",
            "and_count": counts["$and"],
            "add_count": counts["$add"],
        })

    seq_count = sum(v for k, v in counts.items() if SEQ_CELL_RE.fullmatch(k))
    if seq_count >= 4 and counts["$add"] >= 3:
        opportunities.append({
            "kind": "pipeline_adder",
            "seq_cells": seq_count,
            "add_count": counts["$add"],
        })

    dup_regs = _detect_dup_regs(mod)
    if dup_regs:
        opportunities.append({
            "kind": "dup_reg_accum",
            "groups": len(dup_regs),
            "redundant_bits": sum((g["count"] - 1) * g["width"] for g in dup_regs),
        })

    return {
        "top": top,
        "total_cells": len(mod["cells"]),
        "sequential": seq_count > 0,
        "has_tainted_xz": bool(tainted),
        "top_cell_types": dict(counts.most_common(8)),
        "opportunities": opportunities,
    }


def analyze_rtl_file(rtl_path, *, top=None, opt_pass="opt -full", cache=None):
    rtl = Path(rtl_path)
    src = rtl.read_text(encoding="utf-8-sig")
    top = top or top_name(src)
    with tempfile.TemporaryDirectory(dir=OUTPUT_DIR) as tmp:
        td = Path(tmp)
        (td / "input.v").write_text(src, encoding="utf-8")
        doc = _elaborate(src, top, opt_pass, td, cache if cache is not None else {})
    return analyze_rtlil_doc(doc, top)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("rtl", type=Path)
    parser.add_argument("--top")
    parser.add_argument("--keep-dc", action="store_true")
    args = parser.parse_args()
    opt_pass = _KEEP_UNDEFINED if args.keep_dc else "opt -full"
    rep = analyze_rtl_file(args.rtl, top=args.top, opt_pass=opt_pass)
    print(json.dumps(rep, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
