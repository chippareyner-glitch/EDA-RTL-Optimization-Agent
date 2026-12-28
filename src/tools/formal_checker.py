"""Unbounded output-miter proof at the design's default parameter values.

Supports fast FRAIG-swept combinational equivalence for pure 2-state logic,
exact 4-state miter checking when 'x'/'z' literals are present, and two-stage
sequential verification (clk2fflogic bounded check + async2sync k-induction).
"""

from collections import defaultdict
from itertools import count
import json
from pathlib import Path
import re
from time import monotonic

from src.config import YOSYS_DIR, yosys_config
from src.tools.yosys_runner import check_top, run_yosys, yosys_path
from src.utils.verilog_helper import interface


SEQ_CELL_RE = re.compile(r"\$(?:a?ldff|[as]?dff|dlatch|ff|sr)\w*")
RESET_FF_RE = re.compile(r"\$(?:adff|sdff|aldff|dffsr)\w*")


def output_ports(gold_path, opt_path, top):
    gold = interface(Path(gold_path).read_text(encoding="utf-8-sig"), top)
    opt = interface(Path(opt_path).read_text(encoding="utf-8-sig"), top)
    if gold.signature() != opt.signature():
        raise ValueError("Port or parameter signature mismatch (including order and ranges).")
    ports = [name for name, decl in gold.ports.items() if decl[0] in {"output", "inout"}]
    if not ports:
        raise ValueError("Top module has no observable outputs.")
    return ports


def _has_undef_bits(module):
    """Return True if an elaborated module has any 'x'/'z' bit or parameter."""
    for port in module.get("ports", {}).values():
        if any(b in ("x", "z") for b in port.get("bits", [])):
            return True
    for cell in module.get("cells", {}).values():
        for bits in cell.get("connections", {}).values():
            if any(b in ("x", "z") for b in bits):
                return True
        for val in cell.get("parameters", {}).values():
            if isinstance(val, str) and any(ch in val.lower() for ch in ("x", "z")):
                return True
    return False


def _build_in_masks(n_bits):
    """Build exact 2^n bit-parallel truth-table masks for primary input bits 0..n_bits-1."""
    size = 1 << n_bits
    mask = (1 << size) - 1
    masks = []
    for idx in range(n_bits):
        period = 1 << (idx + 1)
        half = 1 << idx
        v = ((1 << half) - 1) << half
        cur = period
        while cur < size:
            v |= v << cur
            cur <<= 1
        masks.append(v)
    return mask, masks


def eval_2state_module_exhaustive(module, *, max_inputs=16):
    """Evaluate all 2^N input vectors for a pure 2-state mapped combinational module.

    Inputs are ordered deterministically by `(port_name, bit_index)`.
    Returns `(port_order_in, {out_port: tuple_of_int_masks})` or `None` if unsupported.
    """
    if any(SEQ_CELL_RE.fullmatch(c["type"]) for c in module.get("cells", {}).values()):
        return None
    if any(p.get("direction") not in ("input", "output") for p in module.get("ports", {}).values()):
        return None
    if _has_undef_bits(module) or _has_undriven_bits(module):
        return None
    in_entries = []
    for pname in sorted(module.get("ports", {})):
        pinfo = module["ports"][pname]
        if pinfo["direction"] == "input":
            for bidx, b in enumerate(pinfo["bits"]):
                if not isinstance(b, int):
                    return None
                in_entries.append((pname, bidx, b))
    n_in = len(in_entries)
    if n_in == 0 or n_in > max_inputs:
        return None

    mask, in_masks = _build_in_masks(n_in)
    vals = {b: mv for (_, _, b), mv in zip(in_entries, in_masks)}

    def get_v(b):
        if b == "0":
            return 0
        if b == "1":
            return mask
        return vals[b]

    supported = {
        "$_NOT_", "$_BUF_", "$_AND_", "$_OR_", "$_XOR_",
        "$_XNOR_", "$_NAND_", "$_NOR_", "$_ANDNOT_", "$_ORNOT_", "$_MUX_",
    }
    pending = {}
    for cn, c in module.get("cells", {}).items():
        ct = c["type"]
        if ct == "$scopeinfo":
            continue
        if ct not in supported:
            return None
        pending[cn] = c

    while pending:
        progressed = False
        for cn, c in list(pending.items()):
            conns = c["connections"]
            pdirs = c.get("port_directions", {})
            ins = [b for p, bs in conns.items() if pdirs.get(p) == "input" for b in bs]
            if not all(b in ("0", "1") or b in vals for b in ins):
                continue
            t = c["type"]
            if t == "$_NOT_":
                res = mask ^ get_v(conns["A"][0])
            elif t == "$_BUF_":
                res = get_v(conns["A"][0])
            elif t == "$_AND_":
                res = get_v(conns["A"][0]) & get_v(conns["B"][0])
            elif t == "$_OR_":
                res = get_v(conns["A"][0]) | get_v(conns["B"][0])
            elif t == "$_XOR_":
                res = get_v(conns["A"][0]) ^ get_v(conns["B"][0])
            elif t == "$_XNOR_":
                res = mask ^ (get_v(conns["A"][0]) ^ get_v(conns["B"][0]))
            elif t == "$_NAND_":
                res = mask ^ (get_v(conns["A"][0]) & get_v(conns["B"][0]))
            elif t == "$_NOR_":
                res = mask ^ (get_v(conns["A"][0]) | get_v(conns["B"][0]))
            elif t == "$_ANDNOT_":
                res = get_v(conns["A"][0]) & (mask ^ get_v(conns["B"][0]))
            elif t == "$_ORNOT_":
                res = get_v(conns["A"][0]) | (mask ^ get_v(conns["B"][0]))
            else:
                s = get_v(conns["S"][0])
                res = (get_v(conns["B"][0]) & s) | (get_v(conns["A"][0]) & (mask ^ s))
            vals[conns["Y"][0]] = res
            del pending[cn]
            progressed = True
        if not progressed:
            return None

    out = {}
    for pname in sorted(module.get("ports", {})):
        pinfo = module["ports"][pname]
        if pinfo["direction"] == "output":
            if not all(b in ("0", "1") or b in vals for b in pinfo["bits"]):
                return None
            out[pname] = tuple(get_v(b) for b in pinfo["bits"])
    return [(pn, bi) for pn, bi, _ in in_entries], out


def _has_z_bits(module):
    for port in module.get("ports", {}).values():
        if any(b == "z" for b in port.get("bits", [])):
            return True
    for cell in module.get("cells", {}).values():
        for bits in cell.get("connections", {}).values():
            if any(b == "z" for b in bits):
                return True
        for val in cell.get("parameters", {}).values():
            if isinstance(val, str) and "z" in val.lower():
                return True
    return False


def eval_4state_module_exhaustive(module, *, max_inputs=16):
    """Evaluate all 2^N 2-state primary-input vectors under exact IEEE 1364 4-state gate rules.

    Each wire carries canonical dual-rail `(v, u)` masks:
      `u=0, v=0` -> `'0'`, `u=0, v=1` -> `'1'`, `u=1, v=0` -> `'x'`.
    Handles internal `'x'` literals and undriven internal wires conservatively as `'x'`.
    Returns `(port_order_in, {out_port: tuple_of_(v,u)})` or `None` if unsupported (seq/inout/'z').
    """
    if any(SEQ_CELL_RE.fullmatch(c["type"]) for c in module.get("cells", {}).values()):
        return None
    if any(p.get("direction") not in ("input", "output") for p in module.get("ports", {}).values()):
        return None
    if _has_z_bits(module):
        return None
    if any(
        isinstance(val, str) and any(ch in val.lower() for ch in ("x", "z"))
        for c in module.get("cells", {}).values()
        for val in c.get("parameters", {}).values()
    ):
        return None
    in_entries = []
    for pname in sorted(module.get("ports", {})):
        pinfo = module["ports"][pname]
        if pinfo["direction"] == "input":
            for bidx, b in enumerate(pinfo["bits"]):
                if not isinstance(b, int):
                    return None
                in_entries.append((pname, bidx, b))
    n_in = len(in_entries)
    if n_in == 0 or n_in > max_inputs:
        return None

    mask, in_masks = _build_in_masks(n_in)
    vals = {b: (mv, 0) for (_, _, b), mv in zip(in_entries, in_masks)}

    driven = {b for _, _, b in in_entries}
    for c in module.get("cells", {}).values():
        pdirs = c.get("port_directions", {})
        for pname, bits in c["connections"].items():
            if pdirs.get(pname) == "output":
                driven.update(b for b in bits if isinstance(b, int))

    def get_vu(b):
        if b == "0":
            return 0, 0
        if b == "1":
            return mask, 0
        if b == "x":
            return 0, mask
        if b not in driven:
            return 0, mask
        return vals[b]

    def _and(a, b):
        va, ua = a
        vb, ub = b
        a0 = (mask ^ ua) & (mask ^ va)
        b0 = (mask ^ ub) & (mask ^ vb)
        a1 = (mask ^ ua) & va
        b1 = (mask ^ ub) & vb
        d0 = a0 | b0
        d1 = a1 & b1
        return d1, mask ^ (d0 | d1)

    def _or(a, b):
        va, ua = a
        vb, ub = b
        a0 = (mask ^ ua) & (mask ^ va)
        b0 = (mask ^ ub) & (mask ^ vb)
        a1 = (mask ^ ua) & va
        b1 = (mask ^ ub) & vb
        d1 = a1 | b1
        d0 = a0 & b0
        return d1, mask ^ (d0 | d1)

    def _not(a):
        va, ua = a
        return (mask ^ ua) & (mask ^ va), ua

    def _xor(a, b):
        va, ua = a
        vb, ub = b
        u = ua | ub
        return (va ^ vb) & (mask ^ u), u

    def _mux(a, b, s):
        va, ua = a
        vb, ub = b
        vs, us = s
        a0 = (mask ^ ua) & (mask ^ va)
        a1 = (mask ^ ua) & va
        b0 = (mask ^ ub) & (mask ^ vb)
        b1 = (mask ^ ub) & vb
        s0 = (mask ^ us) & (mask ^ vs)
        s1 = (mask ^ us) & vs
        d1 = (s1 & b1) | (s0 & a1) | (us & a1 & b1)
        d0 = (s1 & b0) | (s0 & a0) | (us & a0 & b0)
        return d1, mask ^ (d0 | d1)

    supported = {
        "$_NOT_", "$_BUF_", "$_AND_", "$_OR_", "$_XOR_",
        "$_XNOR_", "$_NAND_", "$_NOR_", "$_ANDNOT_", "$_ORNOT_", "$_MUX_",
    }
    pending = {}
    for cn, c in module.get("cells", {}).items():
        ct = c["type"]
        if ct == "$scopeinfo":
            continue
        if ct not in supported:
            return None
        pending[cn] = c

    while pending:
        progressed = False
        for cn, c in list(pending.items()):
            conns = c["connections"]
            pdirs = c.get("port_directions", {})
            ins = [b for p, bs in conns.items() if pdirs.get(p) == "input" for b in bs]
            if not all(b in ("0", "1", "x") or b not in driven or b in vals for b in ins):
                continue
            t = c["type"]
            if t == "$_NOT_":
                res = _not(get_vu(conns["A"][0]))
            elif t == "$_BUF_":
                res = get_vu(conns["A"][0])
            elif t == "$_AND_":
                res = _and(get_vu(conns["A"][0]), get_vu(conns["B"][0]))
            elif t == "$_OR_":
                res = _or(get_vu(conns["A"][0]), get_vu(conns["B"][0]))
            elif t == "$_XOR_":
                res = _xor(get_vu(conns["A"][0]), get_vu(conns["B"][0]))
            elif t == "$_XNOR_":
                res = _not(_xor(get_vu(conns["A"][0]), get_vu(conns["B"][0])))
            elif t == "$_NAND_":
                res = _not(_and(get_vu(conns["A"][0]), get_vu(conns["B"][0])))
            elif t == "$_NOR_":
                res = _not(_or(get_vu(conns["A"][0]), get_vu(conns["B"][0])))
            elif t == "$_ANDNOT_":
                res = _and(get_vu(conns["A"][0]), _not(get_vu(conns["B"][0])))
            elif t == "$_ORNOT_":
                res = _or(get_vu(conns["A"][0]), _not(get_vu(conns["B"][0])))
            else:
                res = _mux(get_vu(conns["A"][0]), get_vu(conns["B"][0]), get_vu(conns["S"][0]))
            vals[conns["Y"][0]] = res
            del pending[cn]
            progressed = True
        if not progressed:
            return None

    out = {}
    for pname in sorted(module.get("ports", {})):
        pinfo = module["ports"][pname]
        if pinfo["direction"] == "output":
            if not all(b in ("0", "1", "x") or b not in driven or b in vals for b in pinfo["bits"]):
                return None
            out[pname] = tuple(get_vu(b) for b in pinfo["bits"])
    return [(pn, bi) for pn, bi, _ in in_entries], out


def _has_tainted_word_op(module):
    """Return True if any non-bitwise/non-mux word op receives 'x'/'z' or undriven bits.

    Yosys `techmap` lowers `$add`/`$sub`/`$mul`/etc. into 1-bit gates, which changes
    IEEE 1364 word-level X-pessimism (e.g., `8'd0 + 1'bx` becomes `8'b0000000x` instead
    of `8'bxxxxxxxx`). When True, keep the word-level Yosys dual-rail SAT prover.
    """
    word_ops = {
        "$add", "$sub", "$mul", "$div", "$mod", "$pow", "$alu", "$lcu", "$fa", "$macc",
        "$lt", "$le", "$gt", "$ge", "$eq", "$ne", "$shl", "$shr", "$sshl", "$sshr", "$shift", "$shiftx",
    }
    driven = set()
    for pinfo in module.get("ports", {}).values():
        if pinfo.get("direction") in ("input", "inout"):
            driven.update(b for b in pinfo.get("bits", []) if isinstance(b, int))
    for cell in module.get("cells", {}).values():
        pdirs = cell.get("port_directions", {})
        for pn, bs in cell.get("connections", {}).items():
            if pdirs.get(pn) == "output":
                driven.update(b for b in bs if isinstance(b, int))
    tainted = set()
    changed = True
    while changed:
        changed = False
        for cell in module.get("cells", {}).values():
            pdirs = cell.get("port_directions", {})
            ins, outs = [], []
            for pn, bs in cell.get("connections", {}).items():
                if pdirs.get(pn) == "output":
                    outs.extend(b for b in bs if isinstance(b, int))
                else:
                    ins.extend(bs)
            if any(b in ("x", "z") or (isinstance(b, int) and (b not in driven or b in tainted)) for b in ins):
                if cell["type"] in word_ops:
                    return True
                for ob in outs:
                    if ob not in tainted:
                        tainted.add(ob)
                        changed = True
    return False


def _try_exhaustive_comb_proof(work, ports, *, has_undef, dead_x_cleared, timeout, yosys_bin=None):
    """Attempt exact 2^N bit-parallel equivalence check for <=16-input 2-state or 4-state designs."""
    src_cmds = (
        "read_json reference_2s.json\nread_json candidate_2s.json"
        if dead_x_cleared
        else "read_rtlil pair.il"
    )
    opt_cmd = "opt -fast" if not has_undef else "opt_expr -keepdc\nopt_clean"
    script = (
        f"{src_cmds}\n"
        f"cd reference\nflatten\ntechmap\n{opt_cmd}\ncd ..\n"
        f"cd candidate\nflatten\ntechmap\n{opt_cmd}\ncd ..\n"
        "write_json exh_pair.json\n"
    )
    try:
        run_yosys(script, work, name="exh_prep", timeout=min(timeout, 15.0), yosys_bin=yosys_bin)
        mods = json.loads((work / "exh_pair.json").read_text(encoding="utf-8")).get("modules", {})
        if "reference" not in mods or "candidate" not in mods:
            return None
        if has_undef:
            r_res = eval_4state_module_exhaustive(mods["reference"])
            c_res = eval_4state_module_exhaustive(mods["candidate"])
        else:
            r_res = eval_2state_module_exhaustive(mods["reference"])
            c_res = eval_2state_module_exhaustive(mods["candidate"])
        if r_res is None or c_res is None or r_res[0] != c_res[0]:
            return None
        in_order, r_out = r_res
        _, c_out = c_res
        for p in sorted(ports):
            rv, cv = r_out.get(p), c_out.get(p)
            if rv is None or cv is None or len(rv) != len(cv):
                return None
            for bidx, (rm, cm) in enumerate(zip(rv, cv)):
                diff = (rm[0] ^ cm[0]) | (rm[1] ^ cm[1]) if has_undef else (rm ^ cm)
                if diff:
                    bad_idx = (diff & -diff).bit_length() - 1
                    witness = []
                    seen_p = {}
                    for pos, (pn, pi) in enumerate(in_order):
                        seen_p.setdefault(pn, {})[pi] = (bad_idx >> pos) & 1
                    for pn in sorted(seen_p):
                        bits = "".join(str(seen_p[pn][k]) for k in sorted(seen_p[pn], reverse=True))
                        witness.append(f"{pn}={len(bits)}'b{bits}")

                    def output_bit(rail):
                        value, unknown = rail if has_undef else (rail, 0)
                        return "x" if (unknown >> bad_idx) & 1 else str((value >> bad_idx) & 1)

                    wstr = f" (witness {', '.join(witness[:6])}, gold={output_bit(rm)}, opt={output_bit(cm)})"
                    kind = "4-state " if has_undef else ""
                    return False, f"Output mismatch in exhaustive {kind}2^{len(in_order)} proof on {p}[{bidx}]{wstr}"
        note = "; dead-X eliminated" if dead_x_cleared else ""
        kind = "4-state " if has_undef else ""
        return True, f"Exhaustive {kind}2^{len(in_order)} bit-parallel proof verified {', '.join(ports)} (default parameters{note})."
    except (OSError, RuntimeError, ValueError):
        return None


def _sanitize_xz_to_zero(module):
    """Return a copy of a module with 'x'/'z' and undriven input bits replaced by '0'."""
    out = json.loads(json.dumps(module))
    driven = set()
    for port in out.get("ports", {}).values():
        if port.get("direction") == "input":
            driven.update(b for b in port.get("bits", []) if isinstance(b, int))
    for cell in out["cells"].values():
        pdirs = cell.get("port_directions", {})
        for pname, bits in cell["connections"].items():
            if pdirs.get(pname) == "output":
                driven.update(b for b in bits if isinstance(b, int))
    for cell in out["cells"].values():
        pdirs = cell.get("port_directions", {})
        conns = cell["connections"]
        for pname, bits in list(conns.items()):
            is_out = pdirs.get(pname) == "output"
            if any(b in ("x", "z") or (not is_out and isinstance(b, int) and b not in driven) for b in bits):
                conns[pname] = [
                    "0" if (b in ("x", "z") or (not is_out and isinstance(b, int) and b not in driven)) else b
                    for b in bits
                ]
    return out


def _build_x_reachability_monitor(module):
    """Build a conservative 2-state combinational monitor proving no 'x'/'z' reaches any output.

    Sound under IEEE 1364 4-state semantics (assuming 2-state primary inputs, matching
    `sat -set-def-inputs`):
    - Any sequential cell, inout port, x/z port bit, or x/z cell parameter bails out.
    - 'x'/'z' constant bits and undriven internal wire bits inject taint=1.
    - `$mux`/`$pmux` route per-bit taint via the clean select signal and force taint=1
      whenever any select bit is tainted (by DAG induction, when select taint is 0 the
      clean select equals the exact 4-state select value).
    - All other cells conservatively OR the taint of every input bit onto every output
      bit, rejecting `0 * x`, `x ^ x`, `$eqx`/`$nex`, arithmetic, etc. unless blocked by
      a provably clean downstream mux.
    """
    if any(SEQ_CELL_RE.fullmatch(c["type"]) for c in module["cells"].values()):
        return None, None
    for port in module.get("ports", {}).values():
        if port.get("direction") not in {"input", "output"}:
            return None, None
        if any(b in ("x", "z") for b in port.get("bits", [])):
            return None, None
    for cell in module["cells"].values():
        for val in cell.get("parameters", {}).values():
            if isinstance(val, str) and any(ch in val.lower() for ch in ("x", "z")):
                return None, None

    max_bit = 1
    driven_bits = set()
    for port in module["ports"].values():
        max_bit = max([max_bit] + [b for b in port["bits"] if isinstance(b, int)])
        if port["direction"] == "input":
            driven_bits.update(b for b in port["bits"] if isinstance(b, int))
    for net in module.get("netnames", {}).values():
        max_bit = max([max_bit] + [b for b in net["bits"] if isinstance(b, int)])
    for cell in module["cells"].values():
        pdirs = cell.get("port_directions", {})
        for pname, bits in cell["connections"].items():
            max_bit = max([max_bit] + [b for b in bits if isinstance(b, int)])
            if pdirs.get(pname) == "output":
                driven_bits.update(b for b in bits if isinstance(b, int))

    def new_bit():
        nonlocal max_bit
        max_bit += 1
        return max_bit

    taint_map = {}
    for port in module["ports"].values():
        if port["direction"] == "input":
            for b in port["bits"]:
                if isinstance(b, int):
                    taint_map[b] = "0"

    def get_t(b):
        if b in ("x", "z"):
            return "1"
        if b in ("0", "1"):
            return "0"
        if b not in driven_bits:
            return "1"
        if b not in taint_map:
            taint_map[b] = new_bit()
        return taint_map[b]

    cells = {}
    cid = count(1)

    def gate_reduce_or(bits):
        uniq = []
        seen = set()
        for b in bits:
            if b == "1":
                return "1"
            if b == "0" or b in seen:
                continue
            seen.add(b)
            uniq.append(b)
        if not uniq:
            return "0"
        if len(uniq) == 1:
            return uniq[0]
        out = new_bit()
        cells[f"$xr_or_{next(cid)}"] = {
            "hide_name": 1, "type": "$reduce_or",
            "parameters": {"A_SIGNED": 0, "A_WIDTH": len(uniq), "Y_WIDTH": 1},
            "attributes": {}, "port_directions": {"A": "input", "Y": "output"},
            "connections": {"A": uniq, "Y": [out]},
        }
        return out

    def gate_mux(sel, a, b):
        if a == b:
            return a
        if sel == "0":
            return a
        if sel == "1":
            return b
        out = new_bit()
        cells[f"$xr_mux_{next(cid)}"] = {
            "hide_name": 1, "type": "$mux",
            "parameters": {"WIDTH": 1},
            "attributes": {},
            "port_directions": {"A": "input", "B": "input", "S": "input", "Y": "output"},
            "connections": {"A": [a], "B": [b], "S": [sel], "Y": [out]},
        }
        return out

    def connect_out(orig_b, taint_b):
        if not isinstance(orig_b, int):
            return
        target = get_t(orig_b)
        if target in ("0", "1", taint_b):
            return
        cells[f"$xr_buf_{next(cid)}"] = {
            "hide_name": 1, "type": "$pos",
            "parameters": {"A_SIGNED": 0, "A_WIDTH": 1, "Y_WIDTH": 1},
            "attributes": {}, "port_directions": {"A": "input", "Y": "output"},
            "connections": {"A": [taint_b], "Y": [target]},
        }

    def clean_bit(b):
        return "0" if b in ("x", "z") else b

    for cname, cell in module["cells"].items():
        ctype = cell["type"]
        conns = cell["connections"]
        pdirs = cell.get("port_directions", {})
        clean_conns = {p: [clean_bit(b) for b in bs] for p, bs in conns.items()}
        cells[cname] = {**cell, "attributes": {}, "connections": clean_conns}

        if ctype == "$mux" and len(conns.get("S", ())) == 1 and len(conns.get("A", ())) == len(conns.get("B", ())) == len(conns.get("Y", ())):
            s_orig = conns["S"][0]
            s_clean = clean_bit(s_orig)
            s_t = get_t(s_orig)
            for a_b, b_b, y_b in zip(conns["A"], conns["B"], conns["Y"]):
                connect_out(y_b, gate_reduce_or([s_t, gate_mux(s_clean, get_t(a_b), get_t(b_b))]))
        elif ctype == "$pmux" and conns.get("S") and conns.get("Y") and len(conns.get("A", ())) == len(conns["Y"]) and len(conns.get("B", ())) == len(conns["Y"]) * len(conns["S"]):
            s_orig = conns["S"]
            s_clean = [clean_bit(b) for b in s_orig]
            s_t = gate_reduce_or([get_t(b) for b in s_orig])
            width = len(conns["Y"])
            for i in range(width):
                acc = get_t(conns["A"][i])
                for k, sb in enumerate(s_clean):
                    acc = gate_mux(sb, acc, get_t(conns["B"][k * width + i]))
                connect_out(conns["Y"][i], gate_reduce_or([s_t, acc]))
        else:
            in_ts = [get_t(b) for p, bs in conns.items() if pdirs.get(p) != "output" for b in bs]
            cell_t = gate_reduce_or(in_ts)
            for p, bs in conns.items():
                if pdirs.get(p) == "output":
                    for ob in bs:
                        connect_out(ob, cell_t)

    out_ts = []
    ports = {}
    for pname, port in module["ports"].items():
        if port["direction"] == "input":
            ports[pname] = port
        else:
            out_ts.extend(get_t(b) for b in port["bits"])
    trigger = gate_reduce_or(out_ts)
    if trigger in ("0", "1"):
        return None, trigger == "0"
    ports["__x_reach"] = {"direction": "output", "bits": [trigger]}
    return {"modules": {"xmon": {"attributes": {}, "ports": ports, "cells": cells, "netnames": {}}}}, None


def _has_undriven_bits(module):
    """Return True if any cell input or output port reads a wire bit with no driver."""
    driven = set()
    for port in module.get("ports", {}).values():
        if port.get("direction") == "input":
            driven.update(b for b in port.get("bits", []) if isinstance(b, int))
    for cell in module.get("cells", {}).values():
        pdirs = cell.get("port_directions", {})
        for pname, bits in cell["connections"].items():
            if pdirs.get(pname) == "output":
                driven.update(b for b in bits if isinstance(b, int))
    for port in module.get("ports", {}).values():
        if port.get("direction") == "output":
            if any(isinstance(b, int) and b not in driven for b in port.get("bits", [])):
                return True
    for cell in module.get("cells", {}).values():
        pdirs = cell.get("port_directions", {})
        for pname, bits in cell["connections"].items():
            if pdirs.get(pname) != "output":
                if any(isinstance(b, int) and b not in driven for b in bits):
                    return True
    return False


def _prove_module_x_free(module, work, name, *, timeout=15.0, yosys_bin=None):
    """Return True only if no 'x'/'z' or undriven bit in combinational `module` can reach any output."""
    if not _has_undef_bits(module) and not _has_undriven_bits(module):
        return True
    monitor, static_result = _build_x_reachability_monitor(module)
    if static_result is not None:
        return static_result
    if monitor is None:
        return False
    sub = Path(work) / name
    sub.mkdir(parents=True, exist_ok=True)
    (sub / "xmon.json").write_text(json.dumps(monitor), encoding="utf-8")
    proof = sub / "xproof.txt"
    proof.unlink(missing_ok=True)
    script = (
        "read_json xmon.json\n"
        "hierarchy -top xmon\n"
        "opt_expr\nopt_merge\nopt_clean\n"
        "techmap\nopt -fast\n"
        'abc -script "+&get -n; &fraig -y; &put"\n'
        "opt_expr\nopt_merge\nopt_clean\n"
        f"tee -o {proof.name} sat -verify -prove __x_reach 0 xmon\n"
    )
    try:
        run_yosys(script, sub, name="xproof", timeout=timeout, yosys_bin=yosys_bin)
        return proof.is_file() and "SUCCESS!" in proof.read_text(encoding="utf-8", errors="replace")
    except (RuntimeError, OSError, ValueError):
        return False


def add_pipeline_observers(reference, candidate):
    """A register after A+B may match the sum of two registered operands.

    Build read-only observations for such aligned stages. They become miter
    outputs subject to the same base and induction obligations as the real ports.
    """
    def register_chains(module):
        chains = {}
        for cell in module["cells"].values():
            if cell["type"] in {"$dff", "$adff", "$sdff", "$dffe", "$adffe", "$sdffe"}:
                pins = cell["connections"]
                if "D" in pins and "Q" in pins:
                    chains[tuple(pins["D"])] = tuple(pins["Q"])
        return chains

    gold_reg = register_chains(reference)
    gate_reg = register_chains(candidate)
    if not gold_reg or not gate_reg:
        return False
    input_map = {bit: bit for bit in "01xz"}
    for port, iface in reference["ports"].items():
        if iface["direction"] == "input":
            input_map.update(zip(candidate["ports"][port]["bits"], iface["bits"]))
    buses = [signal["bits"] for group in ("netnames", "ports") for signal in reference[group].values()]
    buses.extend(bus for cell in reference["cells"].values() for bus in cell["connections"].values())
    bit_id = count(1 + max((b for bus in buses for b in bus if isinstance(b, int)), default=1))
    used_names = set(reference["netnames"]) | set(candidate["netnames"])
    used_names.update(reference["cells"])
    used_names.update(candidate["cells"])
    index = count()
    changed = False
    for cell in candidate["cells"].values():
        if cell["type"] != "$add":
            continue
        pins = cell["connections"]
        if any(bit not in input_map for bit in pins["A"] + pins["B"]):
            continue
        left, right = (tuple(input_map[b] for b in pins[p]) for p in ("A", "B"))
        summed = tuple(pins["Y"])
        seen = set()
        while left in gold_reg and right in gold_reg and summed in gate_reg:
            left, right, summed = gold_reg[left], gold_reg[right], gate_reg[summed]
            if (left, right, summed) in seen:
                break
            seen.add((left, right, summed))
            name = next(n for i in index if (n := f"__eda_observe_sum_{i}") not in used_names
                        and n + "_add" not in used_names)
            result = [next(bit_id) for _ in summed]
            reference["cells"][name + "_add"] = {
                **cell, "attributes": {},
                "connections": {"A": list(left), "B": list(right), "Y": result},
            }
            for module, bits in ((reference, result), (candidate, list(summed))):
                module["ports"][name] = {"direction": "output", "bits": bits}
                module["netnames"][name] = {"hide_name": 0, "bits": bits, "attributes": {}}
            changed = True
    return changed


def _extract_state_Analysis(modules):
    """Collect state nets and identify which state bits have reset or init values."""
    states = []
    init_backed = []
    for name in ("reference", "candidate"):
        module = modules[name]
        state_bits = set()
        reset_bits = set()
        for net_info in module["netnames"].values():
            if "init" in net_info.get("attributes", {}):
                reset_bits.update(b for b in net_info["bits"] if isinstance(b, int))
        for cell in module["cells"].values():
            if SEQ_CELL_RE.fullmatch(cell["type"]):
                q_bits = [b for b in cell["connections"].get("Q", []) if isinstance(b, int)]
                state_bits.update(q_bits)
                if RESET_FF_RE.fullmatch(cell["type"]):
                    reset_bits.update(q_bits)
        net_widths = {}
        net_reset = set()
        for net, signal in module["netnames"].items():
            if (net not in module["ports"]
                    and re.fullmatch(r"[a-zA-Z_][\w.]*(?:\[\d+\])*", net)
                    and signal["bits"]
                    and all(bit in state_bits for bit in signal["bits"])):
                net_widths[net] = len(signal["bits"])
                if all(bit in reset_bits for bit in signal["bits"]):
                    net_reset.add(net)
        states.append(net_widths)
        init_backed.append(net_reset)
    return states, init_backed


def state_invariant_commands(work):
    """Strengthen induction with common state names, proved as extra outputs."""
    full_cmds, _, _ = _build_invariant_commands(work)
    return full_cmds


def _parse_sat_counterexample(text):
    """Parse the final SAT counterexample table when FAIL! occurred (not maxsteps induction noise)."""
    if not text or "Reached maximum number of time steps" in text:
        return None
    matches = list(re.finditer(r"^\s*(?P<timed>Time\s+)?Signal Name\b", text, re.M))
    if not matches:
        return None
    block = text[matches[-1].end():]
    timed = bool(matches[-1].group("timed"))
    steps = {}
    trigger_steps = []
    for raw in block.splitlines():
        line = raw.strip()
        if not line or line.startswith("---"):
            continue
        if line.startswith(("ERROR:", "End of script", "** ")):
            break
        parts = line.split()
        if timed:
            if len(parts) < 5:
                continue
            step_tok, sig, dec_tok, _, bin_tok = parts[0], parts[1], parts[2], parts[3], parts[-1]
            if step_tok == "init":
                step = 0
            elif step_tok.isdigit():
                step = int(step_tok)
            else:
                continue
        else:
            if len(parts) < 4:
                continue
            step = 1
            sig, dec_tok, _, bin_tok = parts[0], parts[1], parts[2], parts[-1]
        clean_sig = sig.lstrip("\\")
        steps.setdefault(step, {})[clean_sig] = (dec_tok, bin_tok)
        if clean_sig == "trigger" and "1" in bin_tok and step >= 1:
            trigger_steps.append(step)
    if not steps:
        return None
    fail_step = min(trigger_steps) if trigger_steps else max(steps)
    return fail_step, steps


def _query_comb_outputs(work, inputs_step1, yosys_bin=None):
    """Best-effort fast evaluation of gold vs gate output values at a failing SAT input vector."""
    if not inputs_step1 or not (work / "pair.il").is_file():
        return []
    set_args = []
    for name, (_, bin_val) in list(inputs_step1.items())[:16]:
        if re.fullmatch(r"[01]+", bin_val):
            set_args.append(f"-set \\in_{name} {len(bin_val)}'b{bin_val}")
    if not set_args:
        return []
    script = (
        "read_rtlil pair.il\n"
        "miter -equiv -flatten -make_outputs reference candidate cmp_w\n"
        "hierarchy -top cmp_w\n"
        "opt_expr -keepdc\n"
        f"sat -set-def-inputs {' '.join(set_args)} -show-ports cmp_w\n"
    )
    try:
        out = run_yosys(script, work, name="witness", timeout=3.0, yosys_bin=yosys_bin)
        parsed = _parse_sat_counterexample(out)
        if not parsed:
            return []
        _, steps = parsed
        sigs = steps.get(1, {})
        diffs = []
        for sname, (g_dec, g_bin) in sigs.items():
            if sname.startswith("gold_"):
                port = sname[5:]
                cand_pair = sigs.get("gate_" + port)
                if cand_pair and cand_pair[1] != g_bin:
                    gv = g_dec if g_dec != "--" else f"{len(g_bin)}'b{g_bin}"
                    cv = cand_pair[0] if cand_pair[0] != "--" else f"{len(cand_pair[1])}'b{cand_pair[1]}"
                    diffs.append((port, gv, cv))
        return diffs
    except (RuntimeError, ValueError, OSError):
        return []


def _format_sat_witness(work, text, *, state_map=None, yosys_bin=None, is_comb=False):
    parsed = _parse_sat_counterexample(text)
    if not parsed:
        return ""
    fail_step, steps = parsed
    sigs = steps.get(fail_step, {})
    inputs = {k[3:]: v for k, v in sigs.items() if k.startswith("in_") and k[3:].lower() not in {"clk", "clock"}}
    in_parts = []
    for name, (dec_tok, bin_tok) in list(inputs.items())[:5]:
        val = dec_tok if (dec_tok != "--" and len(bin_tok) > 1) else f"{len(bin_tok)}'b{bin_tok}"
        in_parts.append(f"{name}={val}")

    diffs = _query_comb_outputs(work, inputs, yosys_bin=yosys_bin) if is_comb else []
    diff_parts = [f"{p}: gold={gv} vs opt={cv}" for p, gv, cv in diffs[:3]]
    if state_map and 0 in steps:
        init_sigs = steps[0]
        for sname, (_, g_bin) in init_sigs.items():
            if sname.startswith("gold.__eda_proof_state_"):
                short = sname[5:]
                c_pair = init_sigs.get("gate." + short)
                if c_pair and c_pair[1] != g_bin:
                    diff_parts.append(f"state {state_map.get(short, short)} diverged")
                    break

    bits = []
    if in_parts:
        prefix = f"t={fail_step}: " if not is_comb else ""
        bits.append(prefix + ", ".join(in_parts))
    if diff_parts:
        bits.append("outputs: " + "; ".join(diff_parts))
    return (" (witness " + " | ".join(bits) + ")")[:240] if bits else ""


def _build_invariant_commands(work):
    """Return (full_invariant_cmds, observer_only_cmds) for sequential proofs."""
    modules = {}
    for name in ("reference", "candidate"):
        doc = json.loads((work / (name + ".json")).read_text(encoding="utf-8"))
        modules[name] = doc["modules"][name]
    states, init_backed = _extract_state_Analysis(modules)
    candidates = defaultdict(list)
    for name, width in states[1].items():
        candidates[(name.rsplit(".", 1)[-1], width)].append(name)
    all_pairs = []
    reset_pairs = []
    for name, width in sorted(states[0].items()):
        options = candidates[(name.rsplit(".", 1)[-1], width)]
        target = None
        if states[1].get(name) == width:
            target = name
        elif len(options) == 1:
            target = options[0]
        if target is not None:
            all_pairs.append((name, target))
            if name in init_backed[0] and target in init_backed[1]:
                reset_pairs.append((name, target))

    if add_pipeline_observers(modules["reference"], modules["candidate"]):
        (work / "observed.json").write_text(json.dumps({"modules": modules}), encoding="utf-8")
        observer_cmds = ["design -reset", "read_json observed.json"]
    else:
        observer_cmds = []

    def format_expose(pairs):
        cmds = list(observer_cmds)
        if pairs:
            for i, side in enumerate(("reference", "candidate")):
                cmds.append(f"cd {side}")
                for index, pair in enumerate(pairs):
                    cmds.append(f"rename -output {pair[i]} __eda_proof_state_{index}")
                cmds.append("cd ..")
        return "\n".join(cmds)

    # Prefer reset-backed pairs if some unreset scratch FFs exist, while keeping
    # all_pairs as a secondary attempt if needed.
    primary_pairs = reset_pairs if reset_pairs else all_pairs
    state_map = {f"__eda_proof_state_{idx}": pair[0] for idx, pair in enumerate(primary_pairs)}
    return format_expose(primary_pairs), "\n".join(observer_cmds), state_map


class FormalChecker:
    def __init__(self, yosys_bin=None, timeout=None):
        self.yosys_bin = yosys_bin
        self.timeout = timeout or yosys_config.timeout_equiv

    def verify(self, gold_rtl_path, opt_rtl_path, top_module, work_dir):
        work = Path(work_dir)
        deadline = monotonic() + self.timeout
        try:
            ports = output_ports(gold_rtl_path, opt_rtl_path, top_module)
            template = (YOSYS_DIR / "equiv.ys").read_text(encoding="utf-8")
            template = template.replace("@TOP@", check_top(top_module)).replace(
                "@GOLD@", yosys_path(gold_rtl_path)).replace("@CANDIDATE@", yosys_path(opt_rtl_path))
            prep, proof_template = template.split("# PROOF")
            run_yosys(prep, work, name="elaborate", timeout=self.timeout, yosys_bin=self.yosys_bin)

            ref_mod = json.loads((work / "reference.json").read_text(encoding="utf-8"))["modules"]["reference"]
            cand_mod = json.loads((work / "candidate.json").read_text(encoding="utf-8"))["modules"]["candidate"]
            has_seq = any(SEQ_CELL_RE.fullmatch(c["type"]) for c in ref_mod["cells"].values()) or any(
                SEQ_CELL_RE.fullmatch(c["type"]) for c in cand_mod["cells"].values()
            )
            has_undef = _has_undef_bits(ref_mod) or _has_undef_bits(cand_mod) or _has_undriven_bits(ref_mod) or _has_undriven_bits(cand_mod)

            if not has_seq:
                dead_x_cleared = False
                if has_undef:
                    remaining = deadline - monotonic()
                    x_budget = min(max(remaining * 0.4, 0.0), 15.0)
                    if x_budget > 0.5:
                        ref_free = _prove_module_x_free(
                            ref_mod, work, "xfree_ref", timeout=x_budget, yosys_bin=self.yosys_bin
                        )
                        cand_free = False
                        if ref_free:
                            rem2 = deadline - monotonic()
                            cand_free = _prove_module_x_free(
                                cand_mod, work, "xfree_cand",
                                timeout=min(max(rem2 * 0.4, 0.0), 15.0), yosys_bin=self.yosys_bin,
                            )
                        if ref_free and cand_free:
                            # Keep pair.il intact for exact 4-state witness queries on failure.
                            (work / "reference_2s.json").write_text(
                                json.dumps({"modules": {"reference": _sanitize_xz_to_zero(ref_mod)}}),
                                encoding="utf-8",
                            )
                            (work / "candidate_2s.json").write_text(
                                json.dumps({"modules": {"candidate": _sanitize_xz_to_zero(cand_mod)}}),
                                encoding="utf-8",
                            )
                            has_undef = False
                            dead_x_cleared = True

                remaining = deadline - monotonic()
                if remaining <= 0:
                    return False, f"Formal verification exceeded {self.timeout}s; see {work}"
                total_in = sum(
                    len(p["bits"]) for p in ref_mod.get("ports", {}).values() if p.get("direction") == "input"
                )
                if 1 <= total_in <= 16 and not any(
                    p.get("direction") == "inout" for p in ref_mod.get("ports", {}).values()
                ) and (not has_undef or (not _has_tainted_word_op(ref_mod) and not _has_tainted_word_op(cand_mod))):
                    exh = _try_exhaustive_comb_proof(
                        work,
                        ports,
                        has_undef=has_undef,
                        dead_x_cleared=dead_x_cleared,
                        timeout=remaining,
                        yosys_bin=self.yosys_bin,
                    )
                    if exh is not None:
                        return exh
                remaining = deadline - monotonic()
                if remaining <= 0:
                    return False, f"Formal verification exceeded {self.timeout}s; see {work}"
                proof = work / "formal_proof.txt"
                proof.unlink(missing_ok=True)
                fraig = ('techmap\nopt -fast\nabc -script "+&get -n; &fraig -y; &put"\n'
                         'opt_expr\nopt_merge\nopt_clean' if not has_undef else "")
                script = (proof_template
                          .replace("@BMC@", "")
                          .replace("@EXPOSE@", "")
                          .replace("@SEQ_PREP@", "")
                          .replace("@FRAIG@", fraig)
                          .replace("@SAT_MODE@", "")
                          .replace("@INIT_MODE@", "")
                          .replace("@MAXSTEPS@", "")
                          .replace("proof.txt", proof.name))
                if dead_x_cleared:
                    script = script.replace(
                        "read_rtlil pair.il",
                        "read_json reference_2s.json\nread_json candidate_2s.json",
                        1,
                    )
                try:
                    run_yosys(script, work, name="formal", timeout=remaining, yosys_bin=self.yosys_bin)
                    result = proof.read_text(encoding="utf-8", errors="replace")
                    if "SUCCESS!" in result:
                        note = "; dead-X eliminated" if dead_x_cleared else ""
                        return True, f"Yosys SAT proved {', '.join(ports)} (default parameters{note})."
                except RuntimeError as error:
                    result = proof.read_text(encoding="utf-8", errors="replace") if proof.exists() else ""
                    if "FAIL!" in result:
                        witness = _format_sat_witness(work, result, yosys_bin=self.yosys_bin, is_comb=True)
                        return False, f"Output mismatch in combinational SAT proof{witness}; see {proof}"
                    raise error
                return False, f"Unproven combinational equivalence; see {proof}"

            # Sequential design:
            # 1) 4-step clk2fflogic BMC catches async/sync reset and clock-edge polarity bugs.
            # 2) async2sync + k-induction proves unbounded sequential equivalence without
            #    spurious unreachable clk2fflogic latch states.
            bmc_block = (
                "read_rtlil pair.il\n"
                "miter -equiv -flatten reference candidate comparison_bmc\n"
                "hierarchy -top comparison_bmc\n"
                "clk2fflogic\nopt_expr -keepdc\nopt_merge\nopt_clean\n"
                "sat -verify -seq 4 -set-def-inputs -set-init-undef -prove trigger 0 -show-ports comparison_bmc\n"
                "design -reset"
            )
            full_inv, obs_only, state_map = _build_invariant_commands(work)
            attempts = []
            if full_inv and full_inv != obs_only:
                attempts.append(("formal_state", full_inv))
            attempts.append(("formal", obs_only))

            for idx, (name, expose) in enumerate(attempts):
                proof = work / (name + "_proof.txt")
                proof.unlink(missing_ok=True)
                max_steps = 18
                script = (proof_template
                          .replace("@BMC@", bmc_block if idx == 0 else "")
                          .replace("@EXPOSE@", expose)
                          .replace("@SEQ_PREP@", "async2sync")
                          .replace("@FRAIG@", "")
                          .replace("@SAT_MODE@", "-tempinduct")
                          .replace("@INIT_MODE@", "-set-init-undef")
                          .replace("@MAXSTEPS@", f"-maxsteps {max_steps}")
                          .replace("proof.txt", proof.name))
                remaining = deadline - monotonic()
                if remaining <= 0:
                    return False, f"Formal verification exceeded {self.timeout}s; see {work}"
                budget = min(remaining * 0.75, 35.0) if (idx == 0 and len(attempts) > 1) else min(remaining, 35.0)
                try:
                    run_yosys(script, work, name=name, timeout=budget, yosys_bin=self.yosys_bin)
                    result = proof.read_text(encoding="utf-8", errors="replace")
                    if "Induction step proven: SUCCESS!" in result:
                        return True, f"Yosys SAT induction proved {', '.join(ports)} (default parameters)."
                except RuntimeError as error:
                    log_txt = (work / f"{name}.log").read_text(encoding="utf-8", errors="replace") if (work / f"{name}.log").exists() else ""
                    if "comparison_bmc" in log_txt and "FAIL!" in log_txt and not proof.exists():
                        witness = _format_sat_witness(work, log_txt, state_map=state_map)
                        return False, f"Sequential BMC mismatch (reset/clock/initial cycle){witness}; see {work / f'{name}.log'}"
                    if idx == len(attempts) - 1:
                        result = proof.read_text(encoding="utf-8", errors="replace") if proof.exists() else ""
                        if "Reached maximum number of time steps" in result:
                            return False, f"Induction did not converge within {max_steps} steps; see {proof}"
                        if "base case" in result.lower() and "fail!" in result.lower():
                            witness = _format_sat_witness(work, result, state_map=state_map)
                            return False, f"Output mismatch in the SAT base case{witness}; see {proof}"
                        raise error
            return False, f"Unproven equivalence; see {proof}"
        except (ValueError, RuntimeError, OSError) as error:
            return False, str(error)
