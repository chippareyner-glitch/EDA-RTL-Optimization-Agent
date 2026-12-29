"""General RTLIL N-way `$mux`/`$pmux` arithmetic resource sharing (HLS binding).

Recursively hoists `$add`, `$sub`, and `$mul` operations out of mutually exclusive
`$mux` / `$pmux` trees into shared functional units fed by narrower operand muxes:
  - `case(sel): 0: acc + x0*c0; 1: acc + x1*c1; ...` -> `acc + (mux(sel, x) * mux(sel, c))`
  - Also handles multi-operand sums (`acc + m0 + m1`, `acc + m0 + m1 + m2 + m3`) by recursing
    down both hoisted operands.
  - Detects duplicate side outputs computed under a disjoint `$eq(idx, c_d)` / `sel` arm
    (e.g., capturing the final accumulated result into an output register on the `default`/`else`
    branch) and reuses the shared datapath output directly so the duplicated multiplier vanishes.

Strictly preserves 2-state/4-state safety by refusing tainted or explicit `'x'`/`'z'` cones.
"""

from __future__ import annotations

from itertools import count
from typing import Any

from src.optimizer.rtlil_arith import _is_unsigned, _tainted_bits


def _max_bit_id(mod: dict[str, Any]) -> int:
    top_id = 1
    for group in ("ports", "netnames"):
        for info in mod.get(group, {}).values():
            for b in info.get("bits", []):
                if isinstance(b, int) and b > top_id:
                    top_id = b
    for cell in mod.get("cells", {}).values():
        for bits in cell.get("connections", {}).values():
            for b in bits:
                if isinstance(b, int) and b > top_id:
                    top_id = b
    return top_id


def _const_bits_to_int(bits: list) -> int | None:
    val = 0
    for i, b in enumerate(bits):
        if b == "1":
            val |= 1 << i
        elif b != "0":
            return None
    return val


def _param_int(val: Any) -> int:
    if isinstance(val, str):
        return int(val, 2) if val and set(val) <= {"0", "1"} else int(val)
    return int(val)


def _cell_sig(cell: dict[str, Any]) -> tuple | None:
    ctype = cell["type"]
    if ctype not in ("$add", "$sub", "$mul"):
        return None
    params = cell.get("parameters", {})
    a_s = _param_int(params.get("A_SIGNED", 0))
    b_s = _param_int(params.get("B_SIGNED", 0))
    if a_s != b_s:
        return None
    conns = cell["connections"]
    return (
        ctype,
        a_s,
        len(conns.get("A", [])),
        len(conns.get("B", [])),
        len(conns.get("Y", [])),
    )


def apply_mux_resource_sharing(doc: dict[str, Any], top: str, *, max_depth: int = 4) -> bool:
    """Recursively hoist `$add`/`$sub`/`$mul` out of untainted `$mux`/`$pmux` cells."""
    mod = doc["modules"][top]
    tainted = _tainted_bits(mod)
    cells = mod["cells"]

    bit_alloc = count(_max_bit_id(mod) + 1)
    cell_alloc = count(len(cells) + 1)

    def _build_drivers() -> dict[tuple, tuple[str, dict[str, Any]]]:
        drv: dict[tuple, tuple[str, dict[str, Any]]] = {}
        for cn, c in cells.items():
            y = c.get("connections", {}).get("Y")
            if y:
                drv[tuple(y)] = (cn, c)
        return drv

    def _is_clean_bits(bits: list) -> bool:
        return not any(b in ("x", "z") or (isinstance(b, int) and b in tainted) for b in bits)

    def _emit_mux_same_kind(mux_cell: dict[str, Any], arms: list[list], width: int) -> list:
        """Emit a `$mux` or `$pmux` over `arms = [default_arm, b_arm_0, ..., b_arm_{K-1}]`."""
        first = arms[0]
        if all(a == first for a in arms[1:]):
            # All branches pass the exact same operand -> zero mux needed!
            return list(first)
        mtype = mux_cell["type"]
        s_bits = list(mux_cell["connections"]["S"])
        y_bits = [next(bit_alloc) for _ in range(width)]
        cname = f"$msh_mux_{next(cell_alloc)}"
        if mtype == "$mux":
            cells[cname] = {
                "hide_name": 1,
                "type": "$mux",
                "parameters": {"WIDTH": width},
                "attributes": {},
                "port_directions": {"A": "input", "B": "input", "S": "input", "Y": "output"},
                "connections": {"A": list(arms[0]), "B": list(arms[1]), "S": s_bits, "Y": y_bits},
            }
        else:
            flat_b = [bit for arm in arms[1:] for bit in arm]
            cells[cname] = {
                "hide_name": 1,
                "type": "$pmux",
                "parameters": {"WIDTH": width, "S_WIDTH": len(s_bits)},
                "attributes": {},
                "port_directions": {"A": "input", "B": "input", "S": "input", "Y": "output"},
                "connections": {"A": list(arms[0]), "B": flat_b, "S": s_bits, "Y": y_bits},
            }
        return y_bits

    def _split_arms(mux_cell: dict[str, Any]) -> list[list] | None:
        conns = mux_cell["connections"]
        a_bits = conns.get("A", [])
        b_bits = conns.get("B", [])
        s_bits = conns.get("S", [])
        w = len(conns.get("Y", []))
        if w < 4 or not s_bits or len(a_bits) != w:
            return None
        if not _is_clean_bits(a_bits) or not _is_clean_bits(b_bits) or not _is_clean_bits(s_bits):
            return None
        k = len(s_bits)
        if len(b_bits) != k * w:
            return None
        return [list(a_bits)] + [list(b_bits[i * w : (i + 1) * w]) for i in range(k)]

    def _match_eq_decode(bit: Any, bit_drivers: dict[int, tuple[str, dict[str, Any]]]) -> tuple[tuple, int] | None:
        """If `bit` is `$eq(sig, const)` or `$logic_not(sig)` (`sig == 0`), return `(tuple(sig), const_int)`."""
        if not isinstance(bit, int) or bit not in bit_drivers:
            return None
        _, c = bit_drivers[bit]
        if c["type"] == "$logic_not":
            return tuple(c["connections"]["A"]), 0
        if c["type"] != "$eq" or not _is_unsigned(c):
            return None
        a, b = c["connections"]["A"], c["connections"]["B"]
        cv_b = _const_bits_to_int(b)
        if cv_b is not None:
            return tuple(a), cv_b
        cv_a = _const_bits_to_int(a)
        if cv_a is not None:
            return tuple(b), cv_a
        return None

    def _build_bit_drivers() -> dict[int, tuple[str, dict[str, Any]]]:
        bdrv: dict[int, tuple[str, dict[str, Any]]] = {}
        for cn, c in cells.items():
            pdirs = c.get("port_directions", {})
            for p, bs in c.get("connections", {}).items():
                if pdirs.get(p) == "output":
                    for b in bs:
                        if isinstance(b, int):
                            bdrv[b] = (cn, c)
        return bdrv

    def _expr_key(bits: list, drv: dict[tuple, tuple[str, dict[str, Any]]], depth: int = 0) -> tuple:
        tk = tuple(bits)
        if depth >= 6 or tk not in drv:
            return ("bus", tk)
        _, c = drv[tk]
        ct = c["type"]
        if ct not in ("$add", "$sub", "$mul"):
            return ("bus", tk)
        ka = _expr_key(c["connections"]["A"], drv, depth + 1)
        kb = _expr_key(c["connections"]["B"], drv, depth + 1)
        if ct in ("$add", "$mul"):
            return (ct, tuple(sorted((ka, kb), key=str)))
        return (ct, ka, kb)

    def _redirect_default_side_outputs(mux_cell: dict[str, Any], arms: list[list], shared_y: list) -> None:
        """Reuse `shared_y` for side `$mux(cond, dup_default, old)` when `cond` implies `S == 0`.

        Matches patterns such as `case(i) ... default: begin acc <= expr; y <= expr; end endcase`
        where `S` tests `i == 0..K-1` and `cond` tests `i == K` (or `i == 1` for 1-bit `if(!i)`).
        """
        drv = _build_drivers()
        bdrv = _build_bit_drivers()
        s_bits = mux_cell["connections"]["S"]
        default_key = _expr_key(arms[0], drv)
        last_key = _expr_key(arms[-1], drv) if mux_cell["type"] == "$mux" else None

        # Determine disjoint condition for default arm `arms[0]` (all S_j == 0).
        s_decodes = [_match_eq_decode(sb, bdrv) for sb in s_bits]
        common_sig = None
        seen_vals: set[int] = set()
        if all(d is not None for d in s_decodes):
            sigs = {d[0] for d in s_decodes}
            if len(sigs) == 1:
                common_sig = next(iter(sigs))
                seen_vals = {d[1] for d in s_decodes}
        # For 1-bit `$mux`: `S` is `!i` (`$logic_not`), so `default` (`A`, when `S==0`) is `i == 1`!
        s_not_target = None
        if mux_cell["type"] == "$mux" and len(s_bits) == 1 and isinstance(s_bits[0], int) and s_bits[0] in bdrv:
            sc = bdrv[s_bits[0]][1]
            if sc["type"] == "$logic_not" and len(sc["connections"]["A"]) == 1:
                s_not_target = sc["connections"]["A"][0]

        def _implies_arm0(cond_bit: Any, depth: int = 0) -> bool:
            if depth > 4:
                return False
            if common_sig is not None:
                d = _match_eq_decode(cond_bit, bdrv)
                if d is not None and d[0] == common_sig and d[1] not in seen_vals:
                    return True
            if s_not_target is not None and cond_bit == s_not_target:
                return True
            if isinstance(cond_bit, int) and cond_bit in bdrv:
                cc = bdrv[cond_bit][1]
                if cc["type"] in ("$and", "$logic_and"):
                    return any(_implies_arm0(b, depth + 1) for b in cc["connections"]["A"] + cc["connections"]["B"])
                if cc["type"] == "$reduce_and":
                    return any(_implies_arm0(b, depth + 1) for b in cc["connections"]["A"])
            return False

        def _implies_arm1(cond_bit: Any, depth: int = 0) -> bool:
            if depth > 4 or mux_cell["type"] != "$mux" or len(s_bits) != 1:
                return False
            if cond_bit == s_bits[0]:
                return True
            if isinstance(cond_bit, int) and cond_bit in bdrv:
                cc = bdrv[cond_bit][1]
                if cc["type"] in ("$and", "$logic_and"):
                    return any(_implies_arm1(b, depth + 1) for b in cc["connections"]["A"] + cc["connections"]["B"])
                if cc["type"] == "$reduce_and":
                    return any(_implies_arm1(b, depth + 1) for b in cc["connections"]["A"])
            return False

        def _same_cond_as_arm(cond_bit: Any) -> str | None:
            if _implies_arm0(cond_bit):
                return "arm0"
            if last_key is not None and _implies_arm1(cond_bit):
                return "arm1"
            return None

        w = len(shared_y)
        for cn, c in list(cells.items()):
            if c is mux_cell:
                continue
            ct = c["type"]
            if ct == "$mux" and len(c["connections"]["Y"]) == w:
                sb = c["connections"]["S"][0]
                which = _same_cond_as_arm(sb)
                if which == "arm0" and _expr_key(c["connections"]["B"], drv) == default_key:
                    c["connections"]["B"] = list(shared_y)
                elif which == "arm1" and _expr_key(c["connections"]["B"], drv) == last_key:
                    c["connections"]["B"] = list(shared_y)
            elif ct in ("$dffe", "$adffe", "$sdffe", "$dffsre") and len(c["connections"]["D"]) == w:
                en_pol = _param_int(c.get("parameters", {}).get("EN_POLARITY", 1))
                if en_pol != 1:
                    continue
                en_bit = c["connections"]["EN"][0]
                which = _same_cond_as_arm(en_bit)
                if which == "arm0" and _expr_key(c["connections"]["D"], drv) == default_key:
                    c["connections"]["D"] = list(shared_y)
                elif which == "arm1" and _expr_key(c["connections"]["D"], drv) == last_key:
                    c["connections"]["D"] = list(shared_y)
            elif (
                ct == "$pmux"
                and mux_cell["type"] == "$pmux"
                and len(c["connections"]["Y"]) == w
                and c["connections"]["S"] == s_bits
                and _expr_key(c["connections"]["A"], drv) == default_key
            ):
                # Side-output `$pmux` sharing the identical select bus and default expression
                # (e.g., `case(i) ... default: begin acc <= expr; y <= expr; end endcase`).
                c["connections"]["A"] = list(shared_y)

    def _hoist_mux(mux_name: str, depth: int) -> bool:
        if depth > max_depth or mux_name not in cells:
            return False
        mc = cells[mux_name]
        if mc["type"] not in ("$mux", "$pmux"):
            return False
        arms = _split_arms(mc)
        if arms is None or len(arms) < 2:
            return False
        drv = _build_drivers()
        arm_cells = []
        for arm in arms:
            info = drv.get(tuple(arm))
            if info is None:
                return False
            arm_cells.append(info[1])
        sigs = [_cell_sig(ac) for ac in arm_cells]
        if any(s is None for s in sigs) or len(set(sigs)) != 1:
            return False
        ctype, signed_flag, wa, wb, wy = sigs[0]
        if ctype == "$mul" and (wa < 3 or wb < 3):
            return False
        # Hoist multipliers unconditionally (wa/wb >= 3) and wide add/sub units (wy >= 8)
        # so mutually exclusive datapaths like `if (s) z = a+b; else z = c+d;` share one adder.
        def _subtree_has_mul(bits: list, d: int = 0) -> bool:
            if d > 6:
                return False
            info = drv.get(tuple(bits))
            if info is None:
                return False
            cc = info[1]
            if cc["type"] == "$mul":
                return True
            if cc["type"] in ("$add", "$sub"):
                return _subtree_has_mul(cc["connections"]["A"], d + 1) or _subtree_has_mul(
                    cc["connections"]["B"], d + 1
                )
            return False

        is_wide_addsub = ctype in ("$add", "$sub") and wy >= 8
        if not is_wide_addsub and not all(_subtree_has_mul(arm) for arm in arms):
            return False

        # Align commutative `$add`/`$mul` operands to maximize shared buses (e.g. `acc`).
        a_arms = [list(ac["connections"]["A"]) for ac in arm_cells]
        b_arms = [list(ac["connections"]["B"]) for ac in arm_cells]
        if ctype in ("$add", "$mul") and wa == wb:
            # Find any operand bus appearing in most arms and put it in `a_arms`!
            from collections import Counter

            bus_counts = Counter()
            for aa, ba in zip(a_arms, b_arms):
                bus_counts[tuple(aa)] += 1
                if tuple(ba) != tuple(aa):
                    bus_counts[tuple(ba)] += 1
            best_bus, best_cnt = bus_counts.most_common(1)[0]
            if best_cnt >= 2:
                for i in range(len(a_arms)):
                    if tuple(b_arms[i]) == best_bus and tuple(a_arms[i]) != best_bus:
                        a_arms[i], b_arms[i] = b_arms[i], a_arms[i]

        # Remember side-output redirect check BEFORE replacing the mux cell.
        shared_y = list(mc["connections"]["Y"])
        _redirect_default_side_outputs(mc, arms, shared_y)

        # Emit shared operand muxes (zero-mux pass-through when all arms agree on an operand!).
        sel_a = _emit_mux_same_kind(mc, a_arms, wa)
        sel_b = _emit_mux_same_kind(mc, b_arms, wb)

        # Replace the original mux cell with the SINGLE shared arithmetic cell.
        cells[mux_name] = {
            "hide_name": 1,
            "type": ctype,
            "parameters": {
                "A_SIGNED": signed_flag,
                "B_SIGNED": signed_flag,
                "A_WIDTH": wa,
                "B_WIDTH": wb,
                "Y_WIDTH": wy,
            },
            "attributes": {},
            "port_directions": {"A": "input", "B": "input", "Y": "output"},
            "connections": {"A": sel_a, "B": sel_b, "Y": shared_y},
        }

        # Recurse onto newly emitted operand muxes (e.g., `mac8_v5` / `mac8_v6` nested sums!).
        drv_after = _build_drivers()
        for sel_bus in (sel_a, sel_b):
            info = drv_after.get(tuple(sel_bus))
            if info is not None and info[1]["type"] in ("$mux", "$pmux"):
                _hoist_mux(info[0], depth + 1)
        return True

    changed = False
    for cn in list(cells.keys()):
        if cn in cells and cells[cn]["type"] in ("$mux", "$pmux"):
            if _hoist_mux(cn, 0):
                changed = True
    return changed
