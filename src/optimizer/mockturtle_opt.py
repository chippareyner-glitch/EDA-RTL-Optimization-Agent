"""Optional EPFL `mockturtle` (`aigverse`) AIG optimization bridge with 4-state taint isolation.

Losslessly roundtrips pure 2-state combinational Yosys modules (or partitioned `<top>__core2s`
subcircuits) through AIGER + JSON port mapping, preserving exact port names, widths, port order,
and constant 0/1 output bits. Runs `aigverse` inside an isolated subprocess so any native C++
failure cannot disrupt the host process.
"""

from __future__ import annotations

import json
from pathlib import Path
import re
import subprocess
import sys

from src.optimizer.rtlil_arith import (
    SEQ_CELL_RE,
    _KEEP_UNDEFINED,
    _elaborate,
    _tainted_bits,
    _wrap_parameterized_netlist,
    partition_2state_subcircuit,
)
from src.tools.yosys_runner import check_top, run_yosys
from src.utils.verilog_helper import interface


def is_available() -> bool:
    try:
        import aigverse  # noqa: F401
        return True
    except ImportError:
        return False


# Verified zero-error mockturtle operators (avoids `esop`/`exorcism` and `mt-rf-dc` native crashes).
MOCKTURTLE_RECIPES = {
    "mt-sop-bal",
    "mt-sop-crit",
    "mt-rw-dc",
    "mt-rw-pd",
    "mt-resub-dc",
    "mt-resub-pd",
}

_MT_SUBPROCESS_SCRIPT = """
import sys
from aigverse import algorithms as mt, io as mtio
op, in_aig, out_aig = sys.argv[1], sys.argv[2], sys.argv[3]
n = mtio.read_aiger_into_aig(in_aig)
if op == "mt-sop-bal":
    opt = mt.balancing(n, cut_size=4, cut_limit=12, rebalance_function="sop", sop_both_phases=True)
elif op == "mt-sop-crit":
    opt = mt.balancing(n, cut_size=4, cut_limit=12, rebalance_function="sop", only_on_critical_path=True)
elif op == "mt-rw-dc":
    opt = mt.aig_cut_rewriting(n, cut_size=4, cut_limit=12, use_dont_cares=True, allow_zero_gain=True)
elif op == "mt-rw-pd":
    opt = mt.aig_cut_rewriting(n, cut_size=4, cut_limit=12, use_dont_cares=True, preserve_depth=True)
elif op == "mt-resub-dc":
    opt = mt.aig_resubstitution(n, max_pis=8, max_inserts=3, use_dont_cares=True, window_size=14)
elif op == "mt-resub-pd":
    opt = mt.aig_resubstitution(n, max_pis=8, max_inserts=3, use_dont_cares=True, preserve_depth=True)
else:
    raise ValueError(f"Unknown mockturtle op: {op}")
mtio.write_aiger(opt, out_aig)
"""


def _aiger_roundtrip(mod_doc: dict, mod_name: str, mt_op: str, work: Path, *, timeout: float = 20.0) -> dict:
    only = {"creator": "yosys", "modules": {mod_name: mod_doc}}
    (work / "in_mod.json").write_text(json.dumps(only), encoding="utf-8")
    run_yosys(
        "read_json in_mod.json\ntechmap\nopt -fast\naigmap\nopt_clean\n"
        "write_json pre_aig.json\nwrite_aiger -map core.map core_in.aig",
        work,
        name="mt_exp",
        timeout=timeout,
    )
    pre_mod = json.loads((work / "pre_aig.json").read_text(encoding="utf-8"))["modules"][mod_name]
    out_map, in_map = {}, {}
    for line in (work / "core.map").read_text(encoding="utf-8").splitlines():
        parts = line.split()
        if len(parts) == 4 and parts[0] == "output":
            out_map[int(parts[1])] = (parts[3], int(parts[2]))
        elif len(parts) == 4 and parts[0] == "input":
            in_map[int(parts[1])] = (parts[3], int(parts[2]))
    const_po_bits = {
        (pn, i): b
        for pn, pi in pre_mod["ports"].items()
        if pi["direction"] == "output"
        for i, b in enumerate(pi["bits"])
        if b in ("0", "1")
    }
    in_aig = work / "core_in.aig"
    out_aig = work / "core_out.aig"
    res = subprocess.run(
        [sys.executable, "-c", _MT_SUBPROCESS_SCRIPT, mt_op, str(in_aig), str(out_aig)],
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    if res.returncode != 0 or not out_aig.exists():
        raise RuntimeError(f"mockturtle {mt_op} failed (rc={res.returncode}): {res.stderr.strip()[:120]}")

    run_yosys(
        f"read_aiger -module_name {mod_name} core_out.aig\nwrite_json out_raw.json",
        work,
        name="mt_imp",
        timeout=timeout,
    )
    raw_mod = json.loads((work / "out_raw.json").read_text(encoding="utf-8"))["modules"][mod_name]
    raw_ports = raw_mod["ports"]
    raw_in_list = sorted([k for k in raw_ports if k.startswith("$i")], key=lambda s: int(s[2:]))
    raw_out_list = sorted([k for k in raw_ports if k.startswith("$o")], key=lambda s: int(s[2:]))
    if len(raw_in_list) < len(in_map) or len(raw_out_list) < len(out_map):
        raise ValueError("AIGER port count mismatch after mockturtle optimization")

    max_id = max(
        [b for c in raw_mod["cells"].values() for bs in c["connections"].values() for b in bs if isinstance(b, int)]
        + [b for p in raw_ports.values() for b in p["bits"] if isinstance(b, int)]
        + [10]
    )
    new_ports = {}
    buf_id = 0
    for pn, pi in pre_mod["ports"].items():
        new_bits, pdir = [], pi["direction"]
        if pdir == "input":
            for b_idx in range(len(pi["bits"])):
                max_id += 1
                nb = max_id
                new_bits.append(nb)
                for ai, (mpn, mbi) in in_map.items():
                    if mpn == pn and mbi == b_idx and ai < len(raw_in_list):
                        rk = raw_in_list[ai]
                        buf_id += 1
                        raw_mod["cells"][f"$mt_in_{buf_id}"] = {
                            "hide_name": 1,
                            "type": "$pos",
                            "parameters": {"A_SIGNED": 0, "A_WIDTH": 1, "Y_WIDTH": 1},
                            "attributes": {},
                            "port_directions": {"A": "input", "Y": "output"},
                            "connections": {"A": [nb], "Y": [raw_ports[rk]["bits"][0]]},
                        }
                        break
        else:
            for b_idx in range(len(pi["bits"])):
                if (pn, b_idx) in const_po_bits:
                    new_bits.append(const_po_bits[(pn, b_idx)])
                    continue
                hit = next(
                    (
                        raw_ports[raw_out_list[oi]]["bits"][0]
                        for oi, (mpn, mbi) in out_map.items()
                        if mpn == pn and mbi == b_idx and oi < len(raw_out_list)
                    ),
                    "0",
                )
                new_bits.append(hit)
        new_ports[pn] = {"direction": pdir, "bits": new_bits}
    raw_mod["ports"] = new_ports
    raw_mod["netnames"] = {}
    return raw_mod


def generate_mockturtle_candidate(
    source_for_elab: str,
    original_source: str,
    top: str,
    mt_op: str,
    work_dir: Path,
    *,
    post_abc_cmd: str | None = None,
    abc_rc_text: str | None = None,
    elaboration_cache=None,
    timeout: float = 20.0,
) -> str:
    """Apply an EPFL mockturtle AIG operator (with optional post-ABC script) to a 2-state core."""
    if not is_available():
        raise ValueError("aigverse is not installed")
    if mt_op not in MOCKTURTLE_RECIPES:
        raise ValueError(f"Unknown mockturtle recipe: {mt_op}")
    top = check_top(top)
    work = Path(work_dir)
    work.mkdir(parents=True, exist_ok=True)
    (work / "input.v").write_text(source_for_elab, encoding="utf-8")
    if abc_rc_text:
        (work / "abc.rc").write_text(abc_rc_text, encoding="utf-8")

    doc = _elaborate(source_for_elab, top, _KEEP_UNDEFINED, work, elaboration_cache)
    mod = doc["modules"][top]
    tainted = _tainted_bits(mod)
    has_seq = any(SEQ_CELL_RE.fullmatch(c["type"]) for c in mod["cells"].values())
    internal = f"{top}__mapped"
    cmd_post = f"\n{post_abc_cmd}" if post_abc_cmd else ""

    if not tainted and not has_seq:
        doc["modules"][top] = _aiger_roundtrip(mod, top, mt_op, work, timeout=timeout)
        (work / "opt_mod.json").write_text(
            json.dumps({"creator": "yosys", "modules": {top: doc["modules"][top]}}), encoding="utf-8"
        )
        run_yosys(
            f"read_json opt_mod.json\nopt_expr\nopt_clean{cmd_post}\n"
            f"rename {top} {internal}\nwrite_verilog -noattr mapped.v",
            work,
            name="mt_emit",
            timeout=timeout,
        )
    else:
        submod = f"{top}__core2s"
        if not partition_2state_subcircuit(doc, top, submod, protect_unreset_flags=has_seq):
            raise ValueError(f"No 2-state combinational core for {mt_op}")
        doc["modules"][submod] = _aiger_roundtrip(doc["modules"][submod], submod, mt_op, work, timeout=timeout)
        (work / "part_opt.json").write_text(json.dumps(doc), encoding="utf-8")
        run_yosys(
            f"read_json part_opt.json\ncd {submod}\nopt_expr\nopt_clean{cmd_post}\ncd ..\n"
            f"hierarchy -top {top}\nflatten\nopt_expr -keepdc\nopt_merge\nopt_clean\n"
            f"rename {top} {internal}\nwrite_verilog -noattr mapped.v",
            work,
            name="mt_emit",
            timeout=timeout,
        )

    netlist = (work / "mapped.v").read_text(encoding="utf-8")
    spec = interface(original_source, top)
    porder = ", ".join(spec.ports.keys())
    netlist = re.sub(
        rf"(module\s+{re.escape(internal)}\s*)\([^)]*\)\s*;",
        rf"\g<1>({porder});",
        netlist,
        count=1,
    )
    return _wrap_parameterized_netlist(original_source, top, internal, netlist)
