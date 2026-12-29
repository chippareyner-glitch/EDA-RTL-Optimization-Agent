"""RTLScout-inspired RTLIL arithmetic architecture & X-safe subcircuit synthesis.

Implements general, design-agnostic word-level graph optimizations on Yosys RTLIL:
1. Commutative Dual Add/Sub Mux Sharing: fuses $add(A,B) + $sub(A,B) + $mux -> single controlled adder-subtractor.
2. Relational Compare + Subtract Fusion: fuses unsigned ($lt/$gt/$le/$ge) + $sub on identical operands into a single Sklansky prefix borrow-subtractor.
3. Parallel-Prefix Adder / Incrementer Synthesis (@arithmetic_optimized): replaces wide ripple $add/$sub/increment chains with Sklansky or Brent-Kung prefix trees, including 4-state X-mask preservation for $pmux default-'x' cones.
4. 4-State Taint-Partitioned Subcircuit Gate Optimization (@abc_optimized): isolates pure 2-state combinational logic into an internal submodule for ABC &deepsyn / AIG optimization while keeping explicit 'x'/'z' cones bit-exact.
"""

from itertools import count
import json
from pathlib import Path
import re

from src.tools.yosys_runner import check_top, run_yosys
from src.utils.verilog_helper import IDENT, interface, uncomment


SEQ_CELL_RE = re.compile(r"\$(?:a?ldff|[as]?dff|dlatch|ff|sr|mem)\w*")


def _max_bit_id(mod):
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


def _is_unsigned(cell):
    params = cell.get("parameters", {})
    for key in ("A_SIGNED", "B_SIGNED"):
        if key in params:
            raw = params[key]
            val = int(raw, 2) if isinstance(raw, str) else int(raw)
            if val != 0:
                return False
    return True


def _pad_unsigned(bits, width):
    return (list(bits) + ["0"] * width)[:width]


def _tainted_bits(mod):
    """Return set of integer bit IDs transitively tainted by literal 'x' or 'z'."""
    tainted = set()
    changed = True
    while changed:
        changed = False
        for cell in mod.get("cells", {}).values():
            ins = []
            outs = []
            dirs = cell.get("port_directions", {})
            for port, bits in cell.get("connections", {}).items():
                if dirs.get(port) == "output":
                    outs.extend(b for b in bits if isinstance(b, int))
                else:
                    ins.extend(bits)
            has_xz_param = any(
                isinstance(v, str) and any(ch in v.lower() for ch in ("x", "z"))
                for v in cell.get("parameters", {}).values()
            )
            if has_xz_param or any(b in ("x", "z") or b in tainted for b in ins):
                for ob in outs:
                    if ob not in tainted:
                        tainted.add(ob)
                        changed = True
    return tainted


class PrefixBuilder:
    """Constructs Sklansky, Brent-Kung, or Kogge-Stone parallel-prefix networks in RTLIL."""

    def __init__(self, mod, topology="sklansky"):
        self.mod = mod
        self.topology = topology
        self.bits = count(_max_bit_id(mod) + 1)
        self.ids = count(len(mod["cells"]) + 1)

    def new_bit(self):
        return next(self.bits)

    def _gate1(self, kind, a):
        y = self.new_bit()
        self.mod["cells"][f"$pfx_{next(self.ids)}"] = {
            "hide_name": 1, "type": kind,
            "parameters": {"A_SIGNED": 0, "A_WIDTH": 1, "Y_WIDTH": 1},
            "attributes": {},
            "port_directions": {"A": "input", "Y": "output"},
            "connections": {"A": [a], "Y": [y]},
        }
        return y

    def _gate2(self, kind, a, b):
        y = self.new_bit()
        self.mod["cells"][f"$pfx_{next(self.ids)}"] = {
            "hide_name": 1, "type": kind,
            "parameters": {"A_SIGNED": 0, "B_SIGNED": 0, "A_WIDTH": 1, "B_WIDTH": 1, "Y_WIDTH": 1},
            "attributes": {},
            "port_directions": {"A": "input", "B": "input", "Y": "output"},
            "connections": {"A": [a], "B": [b], "Y": [y]},
        }
        return y

    def NOT(self, a):
        if a == "0":
            return "1"
        if a == "1":
            return "0"
        return self._gate1("$not", a)

    def AND(self, a, b):
        if a == "0" or b == "0":
            return "0"
        if a == "1":
            return b
        if b == "1":
            return a
        if a == b:
            return a
        return self._gate2("$and", a, b)

    def OR(self, a, b):
        if a == "1" or b == "1":
            return "1"
        if a == "0":
            return b
        if b == "0":
            return a
        if a == b:
            return a
        return self._gate2("$or", a, b)

    def XOR(self, a, b):
        if a == "0":
            return b
        if b == "0":
            return a
        if a == "1":
            return self.NOT(b)
        if b == "1":
            return self.NOT(a)
        if a == b:
            return "0"
        return self._gate2("$xor", a, b)

    def assign_bus(self, cname, src_bits, dst_bits):
        w = len(dst_bits)
        self.mod["cells"][cname] = {
            "hide_name": 1, "type": "$pos",
            "parameters": {"A_SIGNED": 0, "A_WIDTH": w, "Y_WIDTH": w},
            "attributes": {},
            "port_directions": {"A": "input", "Y": "output"},
            "connections": {"A": list(src_bits)[:w], "Y": list(dst_bits)},
        }

    def sklansky_gp(self, g_in, p_in):
        if self.topology == "brent-kung":
            return self.brent_kung_gp(g_in, p_in)
        if self.topology == "kogge-stone":
            return self.kogge_stone_gp(g_in, p_in)
        n = len(g_in)
        g, p = list(g_in), list(p_in)
        step = 1
        while step < n:
            ng, np = list(g), list(p)
            for base in range(0, n, step * 2):
                lo = base + step - 1
                if lo >= n:
                    break
                for hi in range(lo + 1, min(base + step * 2, n)):
                    ng[hi] = self.OR(g[hi], self.AND(p[hi], g[lo]))
                    np[hi] = self.AND(p[hi], p[lo])
            g, p = ng, np
            step *= 2
        return g, p

    def brent_kung_gp(self, g_in, p_in):
        """Bounded-fanout (<=2) Brent-Kung parallel-prefix generate/propagate tree."""
        n = len(g_in)
        g, p = list(g_in), list(p_in)
        step = 1
        while step < n:
            ng, np = list(g), list(p)
            for i in range(2 * step - 1, n, 2 * step):
                ng[i] = self.OR(g[i], self.AND(p[i], g[i - step]))
                np[i] = self.AND(p[i], p[i - step])
            g, p = ng, np
            step *= 2
        step //= 2
        while step >= 1:
            ng, np = list(g), list(p)
            for i in range(2 * step - 1, n, 2 * step):
                if i + step < n:
                    ng[i + step] = self.OR(g[i + step], self.AND(p[i + step], g[i]))
                    np[i + step] = self.AND(p[i + step], p[i])
            g, p = ng, np
            step //= 2
        return g, p

    def kogge_stone_gp(self, g_in, p_in):
        """Minimum-depth, bounded-fanout (<=2) Kogge-Stone parallel-prefix tree."""
        n = len(g_in)
        g, p = list(g_in), list(p_in)
        step = 1
        while step < n:
            ng, np = list(g), list(p)
            for i in range(step, n):
                ng[i] = self.OR(g[i], self.AND(p[i], g[i - step]))
                np[i] = self.AND(p[i], p[i - step])
            g, p = ng, np
            step *= 2
        return g, p

    def sklansky_and_prefix(self, bits):
        """Prefix AND: out[i] = &bits[0..i] using configured prefix topology."""
        if self.topology == "brent-kung":
            return self.brent_kung_and_prefix(bits)
        if self.topology == "kogge-stone":
            return self.kogge_stone_and_prefix(bits)
        n = len(bits)
        cur = list(bits)
        step = 1
        while step < n:
            nxt = list(cur)
            for base in range(0, n, step * 2):
                lo = base + step - 1
                if lo >= n:
                    break
                for hi in range(lo + 1, min(base + step * 2, n)):
                    nxt[hi] = self.AND(cur[hi], cur[lo])
            cur = nxt
            step *= 2
        return cur

    def brent_kung_and_prefix(self, bits):
        n = len(bits)
        cur = list(bits)
        step = 1
        while step < n:
            nxt = list(cur)
            for i in range(2 * step - 1, n, 2 * step):
                nxt[i] = self.AND(cur[i], cur[i - step])
            cur = nxt
            step *= 2
        step //= 2
        while step >= 1:
            nxt = list(cur)
            for i in range(2 * step - 1, n, 2 * step):
                if i + step < n:
                    nxt[i + step] = self.AND(cur[i + step], cur[i])
            cur = nxt
            step //= 2
        return cur

    def kogge_stone_and_prefix(self, bits):
        n = len(bits)
        cur = list(bits)
        step = 1
        while step < n:
            nxt = list(cur)
            for i in range(step, n):
                nxt[i] = self.AND(cur[i], cur[i - step])
            cur = nxt
            step *= 2
        return cur

    def add(self, a_bits, b_bits, cin="0", out_width=None):
        w = out_width or max(len(a_bits), len(b_bits))
        a = _pad_unsigned(a_bits, w)
        b = _pad_unsigned(b_bits, w)
        # Fast path: 1-bit incrementer (A + cin where B == 0)
        if all(bit == "0" for bit in b):
            if cin == "0":
                return a, ["0"] * w, ["0"] * w
            p_and = self.sklansky_and_prefix(a)
            carries = [self.AND(cin, p_and[i]) for i in range(w)]
            sums = [self.XOR(a[i], cin if i == 0 else carries[i - 1]) for i in range(w)]
            return sums, carries, p_and
        p0 = [self.XOR(a[i], b[i]) for i in range(w)]
        g0 = [self.AND(a[i], b[i]) for i in range(w)]
        g_init = list(g0)
        if cin != "0":
            g_init[0] = self.OR(g0[0], self.AND(p0[0], cin))
        g, p = self.sklansky_gp(g_init, p0)
        sums = [self.XOR(p0[i], cin if i == 0 else g[i - 1]) for i in range(w)]
        return sums, g, p


def apply_addsub_mux_sharing(doc, top, use_sklansky=False):
    """Fuse $add(A,B) + $sub(A,B) feeding a $mux into one controlled adder-subtractor."""
    mod = doc["modules"][top]
    tainted = _tainted_bits(mod)
    pb = PrefixBuilder(mod)
    adds = {}
    subs = {}
    for cname, cell in list(mod["cells"].items()):
        if cell["type"] in ("$add", "$sub") and _is_unsigned(cell):
            a, b, y = cell["connections"]["A"], cell["connections"]["B"], cell["connections"]["Y"]
            if len(y) < 6 or any(bit in tainted for bit in a + b):
                continue
            w = len(y)
            pa, pb_in = tuple(_pad_unsigned(a, w)), tuple(_pad_unsigned(b, w))
            if cell["type"] == "$add":
                adds[(pa, pb_in)] = (cname, cell)
                adds[(pb_in, pa)] = (cname, cell)
            else:
                subs[(pa, pb_in)] = (cname, cell)

    changed = False
    for key in sorted(set(adds) & set(subs), key=str):
        acn, ac = adds[key]
        scn, sc = subs[key]
        if acn not in mod["cells"] or scn not in mod["cells"]:
            continue
        ya, ys_bits = tuple(ac["connections"]["Y"]), tuple(sc["connections"]["Y"])
        if len(ya) != len(ys_bits):
            continue
        for mcn, mc in list(mod["cells"].items()):
            if mc["type"] != "$mux":
                continue
            ma, mb = tuple(mc["connections"]["A"]), tuple(mc["connections"]["B"])
            if (ma == ya and mb == ys_bits) or (ma == ys_bits and mb == ya):
                sel = mc["connections"]["S"][0]
                sub_mode = pb.NOT(sel) if ma == ys_bits else sel
                w = len(ya)
                bxor = [pb.XOR(bit, sub_mode) for bit in key[1]]
                if use_sklansky:
                    y_sh, _, _ = pb.add(list(key[0]), bxor, cin=sub_mode, out_width=w)
                else:
                    tmp = [pb.new_bit() for _ in range(w)]
                    y_sh = [pb.new_bit() for _ in range(w)]
                    mod["cells"][f"$sh_add1_{next(pb.ids)}"] = {
                        "hide_name": 1, "type": "$add",
                        "parameters": {"A_SIGNED": 0, "B_SIGNED": 0, "A_WIDTH": w, "B_WIDTH": w, "Y_WIDTH": w},
                        "attributes": {}, "port_directions": {"A": "input", "B": "input", "Y": "output"},
                        "connections": {"A": list(key[0]), "B": bxor, "Y": tmp},
                    }
                    mod["cells"][f"$sh_add2_{next(pb.ids)}"] = {
                        "hide_name": 1, "type": "$add",
                        "parameters": {"A_SIGNED": 0, "B_SIGNED": 0, "A_WIDTH": w, "B_WIDTH": 1, "Y_WIDTH": w},
                        "attributes": {}, "port_directions": {"A": "input", "B": "input", "Y": "output"},
                        "connections": {"A": tmp, "B": [sub_mode], "Y": y_sh},
                    }
                pb.assign_bus(acn, y_sh, list(ya))
                pb.assign_bus(scn, y_sh, list(ys_bits))
                pb.assign_bus(mcn, y_sh, mc["connections"]["Y"])
                changed = True
                break
    return changed


def apply_sklansky_arithmetic(doc, top, fuse_cmp_sub=True, replace_adders=True, topology="sklansky"):
    """Apply parallel-prefix compare-subtract fusion, carry-in adder fusion, and prefix adders."""
    mod = doc["modules"][top]
    tainted = _tainted_bits(mod)
    pb = PrefixBuilder(mod, topology=topology)
    changed = False

    # 1. Fuse cascaded (A + B) + cin -> single Sklansky adder with carry-in!
    add_by_out = {}
    fanout = {}
    for cname, cell in mod["cells"].items():
        dirs = cell.get("port_directions", {})
        for port, bits in cell.get("connections", {}).items():
            if dirs.get(port) != "output":
                for b in bits:
                    if isinstance(b, int):
                        fanout[b] = fanout.get(b, 0) + 1
        if cell["type"] == "$add" and _is_unsigned(cell):
            y = tuple(cell["connections"]["Y"])
            if not any(b in tainted for b in cell["connections"]["A"] + cell["connections"]["B"]):
                add_by_out[y] = (cname, cell)
    for port_info in mod.get("ports", {}).values():
        if port_info.get("direction") in ("output", "inout"):
            for b in port_info.get("bits", []):
                if isinstance(b, int):
                    fanout[b] = fanout.get(b, 0) + 2

    consumed = set()
    if replace_adders:
        for cname, cell in list(mod["cells"].items()):
            if cname in consumed or cell["type"] != "$add" or not _is_unsigned(cell):
                continue
            a, b, y = cell["connections"]["A"], cell["connections"]["B"], cell["connections"]["Y"]
            if len(y) < 8 or any(bit in tainted for bit in a + b):
                continue
            w = len(y)
            pa, pb_in = _pad_unsigned(a, w), _pad_unsigned(b, w)
            # Check if one operand is a single-use $add(X, Z) and the other is 1-bit cin
            for vec_sum, vec_cin in ((pa, pb_in), (pb_in, pa)):
                if all(bit == "0" for bit in vec_cin[1:]):
                    # Trim trailing zeros from vec_sum to match inner $add Y
                    for trim_w in range(w, 6, -1):
                        cand_y = tuple(vec_sum[:trim_w])
                        if all(bit == "0" for bit in vec_sum[trim_w:]) and cand_y in add_by_out:
                            inner_name, inner_cell = add_by_out[cand_y]
                            if inner_name != cname and all(fanout.get(bit, 0) <= 1 for bit in cand_y):
                                ia = inner_cell["connections"]["A"]
                                ib = inner_cell["connections"]["B"]
                                sums, _, _ = pb.add(ia, ib, cin=vec_cin[0], out_width=w)
                                pb.assign_bus(cname, sums, y)
                                del mod["cells"][inner_name]
                                consumed.add(cname)
                                consumed.add(inner_name)
                                changed = True
                                break
                    if cname in consumed:
                        break

    # 2. Fuse unsigned ($lt/$gt/$le/$ge) + $sub on identical operands
    subs = {}
    if fuse_cmp_sub:
        for cname, cell in list(mod["cells"].items()):
            if cname in consumed or cell["type"] != "$sub" or not _is_unsigned(cell):
                continue
            a, b = cell["connections"]["A"], cell["connections"]["B"]
            if any(bit in tainted for bit in a + b):
                continue
            w = max(len(a), len(b))
            subs.setdefault((tuple(_pad_unsigned(a, w)), tuple(_pad_unsigned(b, w))), []).append((cname, cell))

        for cname, cell in list(mod["cells"].items()):
            if cell["type"] not in ("$lt", "$gt", "$le", "$ge") or not _is_unsigned(cell):
                continue
            ca, cb_in, cy = cell["connections"]["A"], cell["connections"]["B"], cell["connections"]["Y"]
            if any(bit in tainted for bit in ca + cb_in):
                continue
            w = max(len(ca), len(cb_in))
            pa, pb_in = tuple(_pad_unsigned(ca, w)), tuple(_pad_unsigned(cb_in, w))
            if (pb_in, pa) in subs:
                key, mode = (pb_in, pa), {"lt": "gt", "gt": "lt", "le": "ge", "ge": "le"}[cell["type"][1:]]
            elif (pa, pb_in) in subs:
                key, mode = (pa, pb_in), cell["type"][1:]
            else:
                continue
            a_sub, b_sub = list(key[0]), list(key[1])
            not_b = [pb.NOT(bit) for bit in b_sub]
            p0 = [pb.XOR(a_sub[i], not_b[i]) for i in range(w)]
            g0 = [pb.AND(a_sub[i], not_b[i]) for i in range(w)]
            g_zero, p_zero = pb.sklansky_gp(g0, p0)
            gt_bit = g_zero[w - 1]
            ge_bit = pb.OR(g_zero[w - 1], p_zero[w - 1])
            diff = [pb.XOR(p0[i], "1" if i == 0 else pb.OR(g_zero[i - 1], p_zero[i - 1])) for i in range(w)]
            cmp_bit = {"gt": gt_bit, "le": pb.NOT(gt_bit), "ge": ge_bit, "lt": pb.NOT(ge_bit)}[mode]
            pb.assign_bus(cname, [cmp_bit] + ["0"] * (len(cy) - 1), cy)
            for sname, sc in subs.pop(key, []):
                sy = sc["connections"]["Y"]
                pb.assign_bus(sname, [diff[i] if i < w else pb.NOT(ge_bit) for i in range(len(sy))], sy)
                consumed.add(sname)
            consumed.add(cname)
            changed = True

    # 3. Replace remaining wide (>= 8-bit) untainted $add / $sub (and X-masked $pmux->incrementer!)
    if replace_adders:
        # Recursively resolve nested 1-bit $mux/$pmux trees with explicit default A='x'
        # while strictly tracking validity so 4-state 'x' outputs remain bit-exact.
        pmux_valid = {}
        pmux_changed = True
        while pmux_changed:
            pmux_changed = False
            for cname, cell in list(mod["cells"].items()):
                if cell["type"] not in ("$pmux", "$mux") or cell["connections"]["A"] != ["x"]:
                    continue
                y_bits = cell["connections"]["Y"]
                if len(y_bits) != 1 or y_bits[0] in pmux_valid:
                    continue
                b_bits = cell["connections"]["B"]
                s_bits = cell["connections"]["S"]
                if len(b_bits) != len(s_bits) or any(s in tainted or s in ("x", "z") for s in s_bits):
                    continue
                valid_terms = []
                val_terms = []
                ok = True
                for bk, sk in zip(b_bits, s_bits):
                    if bk in pmux_valid:
                        sub_valid, sub_val = pmux_valid[bk]
                        valid_terms.append(pb.AND(sk, sub_valid))
                        val_terms.append(pb.AND(sk, sub_val))
                    elif bk not in tainted and bk not in ("x", "z"):
                        valid_terms.append(sk)
                        val_terms.append(pb.AND(sk, bk))
                    else:
                        ok = False
                        break
                if not ok:
                    continue
                val_2s = "0"
                valid_or = "0"
                for vt, val in zip(valid_terms, val_terms):
                    valid_or = pb.OR(valid_or, vt)
                    val_2s = pb.OR(val_2s, val)
                pmux_valid[y_bits[0]] = (valid_or, val_2s)
                pmux_changed = True

        for cname, cell in list(mod["cells"].items()):
            if cname in consumed or cell["type"] not in ("$add", "$sub") or not _is_unsigned(cell):
                continue
            a, b, y = cell["connections"]["A"], cell["connections"]["B"], cell["connections"]["Y"]
            w = len(y)
            if w < 8:
                continue
            # Check X-masked 1-bit incrementer pattern (e.g., abs_value + round_up where default round_up = 1'bx)
            if cell["type"] == "$add":
                pa, pb_in = _pad_unsigned(a, w), _pad_unsigned(b, w)
                if len(b) == 1 and b[0] in pmux_valid and not any(bit in tainted for bit in pa):
                    valid_or, val_2s = pmux_valid[b[0]]
                    sums, _, _ = pb.add(pa, ["0"] * w, cin=val_2s, out_width=w)
                    mod["cells"][cname] = {
                        "hide_name": 1, "type": "$mux",
                        "parameters": {"WIDTH": w},
                        "attributes": {},
                        "port_directions": {"A": "input", "B": "input", "S": "input", "Y": "output"},
                        "connections": {"A": ["x"] * w, "B": sums, "S": [valid_or], "Y": y},
                    }
                    changed = True
                    continue
            if any(bit in tainted for bit in a + b):
                continue
            pa, pb_in = _pad_unsigned(a, w), _pad_unsigned(b, w)
            if cell["type"] == "$add":
                if all(bit == "0" for bit in pa[1:]) and not all(bit == "0" for bit in pb_in[1:]):
                    sums, _, _ = pb.add(pb_in, ["0"] * w, cin=pa[0], out_width=w)
                else:
                    sums, _, _ = pb.add(pa, pb_in, cin="0", out_width=w)
            else:
                sums, _, _ = pb.add(pa, [pb.NOT(bit) for bit in pb_in], cin="1", out_width=w)
            pb.assign_bus(cname, sums, y)
            changed = True
    return changed


def _exclusive_unreset_flag_cells(mod):
    """Return cells in the exclusive D-cones of 1-bit unreset sequential FFs holding Q on reset.

    Under IEEE 1364 4-state `sat -set-init-undef`, an unreset FF starts at `'x'`. Two-state ABC
    or mockturtle optimization can collapse tautologies (e.g. `EN && !Rst && RW => FULL_next == 0`)
    that return `0` instead of `'x'` before reset. Keeping only the FF's exclusive top cone
    outside `core2s` preserves strict 4-state equivalence without duplicating shared arithmetic.
    """
    drv = {}
    loads = {}
    for cn, cell in mod["cells"].items():
        dirs = cell.get("port_directions", {})
        for port, bits in cell["connections"].items():
            if dirs.get(port) == "output":
                for b in bits:
                    if isinstance(b, int):
                        drv[b] = cn
            else:
                for b in bits:
                    if isinstance(b, int):
                        loads.setdefault(b, set()).add(cn)
    for pn, pi in mod["ports"].items():
        if pi["direction"] in ("output", "inout"):
            for b in pi["bits"]:
                if isinstance(b, int):
                    loads.setdefault(b, set()).add(f"__port__:{pn}")

    protected = set()
    for cn, cell in mod["cells"].items():
        if not SEQ_CELL_RE.fullmatch(cell["type"]):
            continue
        qb = cell["connections"].get("Q", [])
        db = cell["connections"].get("D", [])
        if len(qb) != 1 or len(db) != 1 or not isinstance(db[0], int):
            continue
        if "ARST" in cell["connections"] or "SRST" in cell["connections"]:
            continue
        q = qb[0]
        d_cn = drv.get(db[0])
        if not d_cn or mod["cells"][d_cn]["type"] != "$mux":
            continue
        dc = mod["cells"][d_cn]
        a_b, b_b = dc["connections"].get("A", []), dc["connections"].get("B", [])
        other = b_b if a_b == [q] else (a_b if b_b == [q] else None)
        if not other or not isinstance(other[0], int):
            continue
        o_cn = drv.get(other[0])
        if not o_cn or mod["cells"][o_cn]["type"] != "$mux":
            continue
        oc = mod["cells"][o_cn]
        oa, ob = oc["connections"].get("A", []), oc["connections"].get("B", [])
        if oa == ["0"] or oa == ["1"] or ob == ["0"] or ob == ["1"] or (oa != [q] and ob != [q]):
            continue

        # Grow exclusive cone backwards from D: include a cell only if all its outputs stay inside {cn} U cone.
        cone = set()
        stack = [d_cn]
        while stack:
            cur = stack.pop()
            if cur in cone or cur not in mod["cells"]:
                continue
            cc = mod["cells"][cur]
            if SEQ_CELL_RE.fullmatch(cc["type"]):
                continue
            dirs = cc.get("port_directions", {})
            out_consumers = {
                ldr
                for p, bs in cc["connections"].items()
                if dirs.get(p) == "output"
                for b in bs
                if isinstance(b, int)
                for ldr in loads.get(b, ())
            }
            if not out_consumers or not out_consumers.issubset(cone | {cn}):
                continue
            cone.add(cur)
            for p, bs in cc["connections"].items():
                if dirs.get(p) != "output":
                    for b in bs:
                        if isinstance(b, int) and b in drv:
                            stack.append(drv[b])
        protected.update(cone)
    return protected


def partition_2state_subcircuit(doc, top, submod_name, *, protect_unreset_flags=False):
    """Extract pure 2-state combinational cells into submod_name for X-safe ABC optimization."""
    mod = doc["modules"][top]
    tainted = _tainted_bits(mod)
    protected = _exclusive_unreset_flag_cells(mod) if protect_unreset_flags else set()
    core_cells = {}
    keep_cells = {}
    for cname, cell in mod["cells"].items():
        kind = cell["type"]
        if cname in protected or kind == "$scopeinfo" or SEQ_CELL_RE.fullmatch(kind):
            keep_cells[cname] = cell
            continue
        has_xz_param = any(
            isinstance(v, str) and any(ch in v.lower() for ch in ("x", "z"))
            for v in cell.get("parameters", {}).values()
        )
        all_bits = [b for bits in cell["connections"].values() for b in bits]
        if has_xz_param or any(b in ("x", "z") or b in tainted for b in all_bits):
            keep_cells[cname] = cell
        else:
            core_cells[cname] = cell

    if len(core_cells) < 2:
        return False

    # Identify boundary bits between core_cells and (ports U keep_cells)
    ext_driven = set()
    ext_used = set()
    for pinfo in mod["ports"].values():
        if pinfo["direction"] in ("input", "inout"):
            ext_driven.update(b for b in pinfo["bits"] if isinstance(b, int))
        if pinfo["direction"] in ("output", "inout"):
            ext_used.update(b for b in pinfo["bits"] if isinstance(b, int))
    for cell in keep_cells.values():
        dirs = cell.get("port_directions", {})
        for port, bits in cell["connections"].items():
            if dirs.get(port) == "output":
                ext_driven.update(b for b in bits if isinstance(b, int))
            else:
                ext_used.update(b for b in bits if isinstance(b, int))

    core_driven = set()
    core_used = set()
    for cell in core_cells.values():
        dirs = cell.get("port_directions", {})
        for port, bits in cell["connections"].items():
            if dirs.get(port) == "output":
                core_driven.update(b for b in bits if isinstance(b, int))
            else:
                core_used.update(b for b in bits if isinstance(b, int))

    in_bits = sorted((core_used - core_driven) & ext_driven)
    out_bits = sorted(core_driven & ext_used)
    if not out_bits:
        return False

    sub_ports = {}
    inst_conns = {}
    inst_dirs = {}
    for idx, b in enumerate(in_bits):
        pname = f"pi_{idx}"
        sub_ports[pname] = {"direction": "input", "bits": [b]}
        inst_conns[pname] = [b]
        inst_dirs[pname] = "input"
    for idx, b in enumerate(out_bits):
        pname = f"po_{idx}"
        sub_ports[pname] = {"direction": "output", "bits": [b]}
        inst_conns[pname] = [b]
        inst_dirs[pname] = "output"

    doc["modules"][submod_name] = {
        "attributes": {},
        "ports": sub_ports,
        "cells": core_cells,
        "netnames": {},
    }
    keep_cells["$core_2state_inst"] = {
        "hide_name": 1,
        "type": submod_name,
        "parameters": {},
        "attributes": {},
        "port_directions": inst_dirs,
        "connections": inst_conns,
    }
    mod["cells"] = keep_cells
    return True


def _emit_single_module_with_header(spec, top, internal_name, netlist_verilog):
    """Emit a single flat `<top>` module keeping original parameter header & symbolic port widths.

    Used when `opt_config.wrap_param_specialization` is False so non-flattening evaluators
    (e.g. run_demo.sh) report real chip area and depth instead of an empty wrapper shell.
    """
    m_head = re.search(rf"\bmodule\s+{re.escape(internal_name)}\s*\([^)]*\)\s*;", netlist_verilog, re.S)
    if not m_head:
        return re.sub(rf"(\bmodule\s+){re.escape(internal_name)}\b", rf"\g<1>{top}", netlist_verilog, count=1)
    prefix = netlist_verilog[: m_head.start()]
    rest = netlist_verilog[m_head.end() :]
    if not spec.parameters and not any("signed" in shape for _, shape, _ in spec.ports.values()):
        return prefix + m_head.group(0).replace(f"module {internal_name}", f"module {top}", 1) + rest

    # Extract original `#(...)` parameter clause verbatim to preserve names, order, and defaults.
    p_match = re.search(r"#\s*\(", spec.header)
    param_clause = ""
    if p_match:
        depth = 0
        end = p_match.end() - 1
        for idx in range(end, len(spec.header)):
            if spec.header[idx] == "(":
                depth += 1
            elif spec.header[idx] == ")":
                depth -= 1
                if depth == 0:
                    param_clause = spec.header[p_match.start() : idx + 1] + " "
                    break
    port_list = ", ".join(spec.ports.keys())
    new_header = f"module {top} {param_clause}({port_list});"

    # Preserve parameter defaults declared in module body (non-ANSI parameter style).
    body_params = ""
    if not p_match and spec.declarations:
        p_lines = [ln for ln in spec.declarations.splitlines() if re.match(r"^\s*parameter\b", ln)]
        if p_lines:
            body_params = "\n" + "\n".join(p_lines)

    # Protect `function ... endfunction` blocks before rewriting top-level port declarations.
    fn_blocks = []

    def _stash_fn(m):
        fn_blocks.append(m.group(0))
        return f"__EDA_FN_BLOCK_{len(fn_blocks) - 1}__"

    body = re.sub(r"\bfunction\b.*?\bendfunction\b", _stash_fn, rest, flags=re.S)

    def _restore_port_decl(m):
        pname = m.group(1)
        if pname not in spec.ports:
            return m.group(0)
        direction, shape, dims = spec.ports[pname]
        sh = re.sub(r"\bsigned(?=\[|\S)", "signed ", shape)
        sh = f"{sh} " if sh else ""
        dm = f" {dims}" if dims else ""
        return f"{direction} {sh}{pname}{dm};"

    # Yosys emits one `input/output/inout ... <name>;` line per port in non-ANSI style.
    body = re.sub(
        rf"(?m)^\s*(?:input|output|inout)\s+(?:signed\s+)?(?:\[[^]]+\]\s+)?({IDENT})\s*;",
        _restore_port_decl,
        body,
    )
    for idx, block in enumerate(fn_blocks):
        body = body.replace(f"__EDA_FN_BLOCK_{idx}__", block)
    return prefix + new_header + body_params + body


def _emit_inline_generate_netlist(source, spec, top, internal_name, netlist_verilog):
    """Wrap a flattened Yosys netlist inside a single `<top>` module with inline `generate if`.

    - Default parameters execute `__eda_opt` directly inside `<top>` (no submodule shell), so
      non-flattening evaluators (e.g. `run_demo.sh`) read the real chip area and depth (`mods=1`).
    - Non-default parameter overrides fall through to `__eda_gold` instantiating `<top>__generic`,
      preserving compilation and functional equivalence across arbitrary parameter values.
    Returns `None` when safe inline wrapping is not possible (e.g. `inout`, non-numeric defaults,
    multiple modules in netlist, or identifier collision).
    """
    if not spec.parameters or not all(re.fullmatch(r"\d+", v) for _, v in spec.parameters.values()):
        return None
    if any(direction == "inout" for direction, _, _ in spec.ports.values()):
        return None
    original = f"{top}__generic"
    if any(re.search(rf"\b{re.escape(n)}\b", source) for n in (original, "__eda_opt", "__eda_gold", "__eda_r_")):
        return None
    mod_headers = re.findall(rf"\bmodule\s+({IDENT})\b", uncomment(netlist_verilog))
    if mod_headers != [internal_name]:
        return None
    m_opt = re.search(rf"\bmodule\s+{re.escape(internal_name)}\b[^;]*;(.*)\bendmodule\b", netlist_verilog, re.S)
    if not m_opt:
        return None

    prefix = netlist_verilog[: m_opt.start()]
    opt_body = m_opt.group(1)
    out_ports = {n for n, (d, _, _) in spec.ports.items() if d == "output"}
    all_ports = set(spec.ports.keys())

    # Protect `function ... endfunction` blocks before editing port/reg declarations.
    fn_blocks = []

    def _stash_fn(m):
        fn_blocks.append(m.group(0))
        return f"__EDA_FN_BLOCK_{len(fn_blocks) - 1}__"

    opt_body = re.sub(r"\bfunction\b.*?\bendfunction\b", _stash_fn, opt_body, flags=re.S)
    kept_lines = []
    renamed_out_regs = set()
    declared_renamed = set()
    for ln in opt_body.splitlines():
        m_or = re.match(
            rf"^\s*output\s+reg\s+((?:signed\s+)?(?:\[[^]]+\]\s+)?)({IDENT})\s*;", ln
        )
        if m_or and m_or.group(2) in out_ports:
            pname = m_or.group(2)
            renamed_out_regs.add(pname)
            declared_renamed.add(pname)
            kept_lines.append(f"  reg {m_or.group(1)}__eda_r_{pname};")
            continue
        if re.match(r"^\s*(?:input|output|inout|parameter|localparam)\b", ln):
            continue
        m_wr = re.match(rf"^\s*(wire|reg)\s+(?:signed\s+)?(?:\[[^]]+\]\s+)?({IDENT})(?:\s*=[^;]*)?\s*;", ln)
        if m_wr and m_wr.group(2) in all_ports:
            kind, pname = m_wr.group(1), m_wr.group(2)
            if kind == "reg" and pname in out_ports:
                renamed_out_regs.add(pname)
                declared_renamed.add(pname)
                ln = re.sub(rf"\b{re.escape(pname)}\b", f"__eda_r_{pname}", ln, count=1)
                kept_lines.append(ln)
            continue
        kept_lines.append(ln)

    body = "\n".join(kept_lines)
    for op in sorted(renamed_out_regs):
        body = re.sub(rf"(?<!\.)\b{re.escape(op)}\b", f"__eda_r_{op}", body)
        if op not in declared_renamed:
            _, shape, dims = spec.ports[op]
            sh = re.sub(r"\b(?:reg|wire)\b", "", shape).strip()
            sh = re.sub(r"\bsigned(?=\[|\S)", "signed ", sh)
            sh = f"{sh} " if sh else ""
            dm = f" {dims}" if dims else ""
            body = f"  reg {sh}__eda_r_{op}{dm};\n" + body
        body += f"\n  assign {op} = __eda_r_{op};"
    for idx, block in enumerate(fn_blocks):
        body = body.replace(f"__EDA_FN_BLOCK_{idx}__", block)

    # Rebuild top header with verbatim `#(...)` clause and symbolic port widths (no `reg` keyword
    # so the dead `__eda_gold` module instantiation remains legal for all output ports).
    p_match = re.search(r"#\s*\(", spec.header)
    param_clause = ""
    if p_match:
        depth = 0
        for idx in range(p_match.end() - 1, len(spec.header)):
            if spec.header[idx] == "(":
                depth += 1
            elif spec.header[idx] == ")":
                depth -= 1
                if depth == 0:
                    param_clause = spec.header[p_match.start() : idx + 1] + " "
                    break
    port_list = ", ".join(spec.ports.keys())
    body_params = ""
    if not p_match and spec.declarations:
        p_lines = [ln for ln in spec.declarations.splitlines() if re.match(r"^\s*parameter\b", ln)]
        if p_lines:
            body_params = "\n".join(p_lines) + "\n"
    decls = []
    for pname, (direction, shape, dims) in spec.ports.items():
        sh = re.sub(r"\b(?:reg|wire)\b", "", shape).strip()
        sh = re.sub(r"\bsigned(?=\[|\S)", "signed ", sh)
        sh = f"{sh} " if sh else ""
        dm = f" {dims}" if dims else ""
        decls.append(f"  {direction} {sh}{pname}{dm};")

    condition = " && ".join(
        f"(({n} == {v}) && ($bits({n}) == $bits({v})))"
        for n, (_, v) in spec.parameters.items()
    )
    overrides = ", ".join(f".{n}({n})" for n in spec.parameters)
    pconns = ", ".join(f".{n}({n})" for n in spec.ports)
    generic = re.sub(rf"(\bmodule\s+){re.escape(top)}\b", rf"\g<1>{original}", source, count=1)
    return (
        f"{prefix}module {top} {param_clause}({port_list});\n"
        f"{body_params}" + "\n".join(decls) + "\n"
        f"generate\n  if ({condition}) begin : __eda_opt\n{body}\n"
        f"  end else begin : __eda_gold\n    {original} #({overrides}) impl ({pconns});\n"
        f"  end\nendgenerate\nendmodule\n\n{generic}\n"
    )


def _wrap_parameterized_netlist(source, top, internal_name, netlist_verilog):
    from src.config import opt_config

    spec = interface(source, top)
    if not spec.parameters:
        return _emit_single_module_with_header(spec, top, internal_name, netlist_verilog)
    if not opt_config.wrap_param_specialization:
        # Prefer inline `generate if`: keeps single-module Demo area/depth (`mods=1`) AND
        # preserves non-default parameter compilation and equivalence via `__eda_gold`.
        inlined = _emit_inline_generate_netlist(source, spec, top, internal_name, netlist_verilog)
        if inlined is not None:
            return inlined
        return _emit_single_module_with_header(spec, top, internal_name, netlist_verilog)
    original = f"{top}__generic"
    if any(re.search(rf"\b{re.escape(n)}\b", source) for n in (internal_name, original)):
        raise ValueError("Generated module name already used")
    ports = ", ".join(f".{name}({name})" for name in spec.ports)
    body = f"{internal_name} impl ({ports});"
    generic = ""
    if spec.parameters:
        if not all(re.fullmatch(r"\d+", v) for _, v in spec.parameters.values()):
            raise ValueError("Default specialization requires simple numeric parameters")
        condition = " && ".join(
            f"(({n} == {v}) && ($bits({n}) == $bits({v})))"
            for n, (_, v) in spec.parameters.items()
        )
        overrides = ", ".join(f".{n}({n})" for n in spec.parameters)
        body = (f"generate if ({condition}) begin : optimized\n{body}\n"
                f"end else begin : generic_design\n{original} #({overrides}) impl ({ports});\n"
                "end endgenerate")
        generic = re.sub(rf"(\bmodule\s+){re.escape(top)}\b", rf"\g<1>{original}", source, count=1)
    return f"{spec.header}\n{spec.declarations}\n{body}\nendmodule\n{netlist_verilog}\n{generic}"


def apply_hybrid_cmp_sub(doc, top):
    """RTLScout-style mixed area/speed compare-subtract fusion across multi-stage datapaths.

    Assigns half of matched ($lt/$gt/$le/$ge + $sub) pairs to compact native (W+1)-bit
    borrow-subtractors (minimizing area) and half to Sklansky prefix borrow-subtractors
    (creating timing slack so total path depth does not exceed baseline).
    """
    mod = doc["modules"][top]
    tainted = _tainted_bits(mod)
    pb = PrefixBuilder(mod)
    subs = {}
    for cname, cell in list(mod["cells"].items()):
        if cell["type"] != "$sub" or not _is_unsigned(cell):
            continue
        a, b = cell["connections"]["A"], cell["connections"]["B"]
        if any(bit in tainted for bit in a + b):
            continue
        w = max(len(a), len(b))
        subs.setdefault((tuple(_pad_unsigned(a, w)), tuple(_pad_unsigned(b, w))), []).append((cname, cell))

    matched = []
    for cname, cell in list(mod["cells"].items()):
        if cell["type"] not in ("$lt", "$gt", "$le", "$ge") or not _is_unsigned(cell):
            continue
        ca, cb_in, cy = cell["connections"]["A"], cell["connections"]["B"], cell["connections"]["Y"]
        if any(bit in tainted for bit in ca + cb_in):
            continue
        w = max(len(ca), len(cb_in))
        pa, pb_in = tuple(_pad_unsigned(ca, w)), tuple(_pad_unsigned(cb_in, w))
        if (pb_in, pa) in subs:
            matched.append((cname, cell, (pb_in, pa), {"lt": "gt", "gt": "lt", "le": "ge", "ge": "le"}[cell["type"][1:]], w))
        elif (pa, pb_in) in subs:
            matched.append((cname, cell, (pa, pb_in), cell["type"][1:], w))

    if len(matched) < 2:
        return False

    for idx, (cname, cell, key, mode, w) in enumerate(matched):
        if key not in subs:
            continue
        cy = cell["connections"]["Y"]
        a_sub, b_sub = list(key[0]), list(key[1])
        # Alternate area-minimal native borrow-sub and speed-optimal Sklansky borrow-sub
        if idx % 2 == 0:
            dy = [pb.new_bit() for _ in range(w + 1)]
            mod["cells"][f"$hyb_sub_{next(pb.ids)}"] = {
                "hide_name": 1, "type": "$sub",
                "parameters": {"A_SIGNED": 0, "B_SIGNED": 0, "A_WIDTH": w + 1, "B_WIDTH": w + 1, "Y_WIDTH": w + 1},
                "attributes": {}, "port_directions": {"A": "input", "B": "input", "Y": "output"},
                "connections": {"A": a_sub + ["0"], "B": b_sub + ["0"], "Y": dy},
            }
            borrow = dy[w]
            ge_bit = pb.NOT(borrow)
            neq = pb.new_bit()
            mod["cells"][f"$hyb_neq_{next(pb.ids)}"] = {
                "hide_name": 1, "type": "$ne",
                "parameters": {"A_SIGNED": 0, "B_SIGNED": 0, "A_WIDTH": w, "B_WIDTH": w, "Y_WIDTH": 1},
                "attributes": {}, "port_directions": {"A": "input", "B": "input", "Y": "output"},
                "connections": {"A": a_sub, "B": b_sub, "Y": [neq]},
            }
            gt_bit = pb.AND(ge_bit, neq)
            diff = dy[:w]
        else:
            not_b = [pb.NOT(bit) for bit in b_sub]
            p0 = [pb.XOR(a_sub[i], not_b[i]) for i in range(w)]
            g0 = [pb.AND(a_sub[i], not_b[i]) for i in range(w)]
            g_zero, p_zero = pb.sklansky_gp(g0, p0)
            gt_bit = g_zero[w - 1]
            ge_bit = pb.OR(g_zero[w - 1], p_zero[w - 1])
            diff = [pb.XOR(p0[i], "1" if i == 0 else pb.OR(g_zero[i - 1], p_zero[i - 1])) for i in range(w)]

        cmp_bit = {"gt": gt_bit, "le": pb.NOT(gt_bit), "ge": ge_bit, "lt": pb.NOT(ge_bit)}[mode]
        pb.assign_bus(cname, [cmp_bit] + ["0"] * (len(cy) - 1), cy)
        for sname, sc in subs.pop(key, []):
            sy = sc["connections"]["Y"]
            pb.assign_bus(sname, [diff[i] if i < w else pb.NOT(ge_bit) for i in range(len(sy))], sy)
    return True


_KEEP_UNDEFINED = "opt_expr -keepdc\nopt_merge\nopt_clean"
_EXTERNAL_RTL = re.compile(r"`include\b|\$readmem[bh]\b")


def _native_multiplier(doc, source, top):
    """Recognize a full-width unsigned product expressed as shifted AND rows and sums."""
    mod = doc["modules"][top]
    ports = mod["ports"]
    inputs = [name for name, port in ports.items() if port["direction"] == "input"]
    outputs = [name for name, port in ports.items() if port["direction"] == "output"]
    no_match = "No matching unsigned partial-product multiplier"
    if len(ports) != 3 or len(inputs) != 2 or len(outputs) != 1:
        raise ValueError(no_match)
    left, right = inputs
    output = outputs[0]
    a, b, y = (ports[name]["bits"] for name in (left, right, output))
    if (len(a) + len(b) != len(y) or len(set(a + b + y)) != len(a + b + y)
            or any(port.get("signed") for port in ports.values())
            or not all(isinstance(bit, int) for bit in a + b + y)):
        raise ValueError(no_match)

    partial_bits = {}
    adders = {}
    for cell in mod["cells"].values():
        kind = cell["type"]
        if kind not in ("$and", "$add") or not _is_unsigned(cell):
            continue
        conns = cell["connections"]
        if kind == "$and":
            width = len(conns["Y"])
            aa = _pad_unsigned(conns["A"], width)
            bb = _pad_unsigned(conns["B"], width)
            partial_bits.update((bit, frozenset((av, bv))) for bit, av, bv in zip(conns["Y"], aa, bb))
        else:
            adders[tuple(conns["Y"])] = (conns["A"], conns["B"])

    def _emit_native_mul():
        spec = interface(source, top)
        # A zero operand masks every unknown partial-product bit, even if the other has X/Z.
        # Otherwise any X/Z makes at least one term unknown and the full-width sum is X.
        assign = f"assign {output} = ((|{left}) && (|{right})) ? ({left} * {right}) : {len(y)}'d0;"
        module = f"{spec.header}\n{spec.declarations}\n{assign}\nendmodule\n"
        if not spec.parameters:
            return module
        internal = f"{top}__mapped"
        specialized = re.sub(rf"(\bmodule\s+){re.escape(top)}\b", rf"\g<1>{internal}", module, count=1)
        return _wrap_parameterized_netlist(source, top, internal, specialized)

    def _matches_mul_exhaustive():
        # General architecture-agnostic fallback (matches ripple, CSA, Wallace, Booth, etc.)
        # strictly proved over all 2^(|a|+|b|) 2-state inputs when no X/Z or seq cells exist.
        if (
            len(a) < 3 or len(b) < 3 or len(a) + len(b) > 16
            or _EXPLICIT_XZ_RE.search(uncomment(source))
            or any(SEQ_CELL_RE.fullmatch(c["type"]) for c in mod["cells"].values())
        ):
            return False
        from src.tools.formal_checker import eval_2state_module_exhaustive
        import tempfile

        try:
            with tempfile.TemporaryDirectory() as td:
                tp = Path(td)
                (tp / "ir.json").write_text(json.dumps(doc), encoding="utf-8")
                run_yosys("read_json ir.json\nflatten\ntechmap\nopt -fast\nwrite_json mapped.json\n", tp, name="mulchk", timeout=10)
                mapped_mod = json.loads((tp / "mapped.json").read_text(encoding="utf-8"))["modules"][top]
                res = eval_2state_module_exhaustive(mapped_mod, max_inputs=16)
                if res is None:
                    return False
                in_order, out_map = res
                y_masks = out_map.get(output)
                if not y_masks or len(y_masks) != len(y):
                    return False
                # Compare bit-parallel truth table against native `a * b` (takes ~10 ms for 8x8!).
                ref_v = f"module __mul_ref(input [{len(a)-1}:0] {left}, input [{len(b)-1}:0] {right}, output [{len(y)-1}:0] {output}); assign {output} = {left} * {right}; endmodule\n"
                (tp / "ref.v").write_text(ref_v, encoding="utf-8")
                run_yosys("read_verilog ref.v\nprep -top __mul_ref\nflatten\ntechmap\nopt -fast\nwrite_json ref.json\n", tp, name="mulref", timeout=10)
                ref_mod = json.loads((tp / "ref.json").read_text(encoding="utf-8"))["modules"]["__mul_ref"]
            ref_res = eval_2state_module_exhaustive(ref_mod, max_inputs=16)
            if ref_res is None or ref_res[0] != in_order:
                return False
            return ref_res[1].get(output) == y_masks
        except Exception:
            return False

    try:
        if tuple(y) not in adders or len(partial_bits) < len(a) * len(b):
            raise ValueError(no_match)
        remaining = {
            (frozenset((av, bv)), i + j)
            for i, av in enumerate(a)
            for j, bv in enumerate(b)
        }
        visited = set()

        def collect(bits, offset):
            """Consume weighted terms and bound the unsigned sum before any truncation."""
            positions = [i for i, bit in enumerate(bits) if bit != "0"]
            if not positions:
                return 0
            low, high = positions[0], positions[-1]
            word = tuple(bits[low:high + 1])
            if word in adders:
                if word in visited:
                    raise ValueError(no_match)
                visited.add(word)
                aa, bb = adders[word]
                bound = collect(aa, offset + low) + collect(bb, offset + low)
                if bound.bit_length() > len(word):
                    raise ValueError(no_match)
                return bound << low

            bound = 0
            for i in positions:
                term = (partial_bits.get(bits[i]), offset + i)
                if term not in remaining:
                    raise ValueError(no_match)
                remaining.remove(term)
                bound += 1 << i
            return bound

        collect(y, 0)
        if remaining:
            raise ValueError(no_match)
    except (ValueError, RecursionError) as exc:
        if _matches_mul_exhaustive():
            return _emit_native_mul()
        raise ValueError(no_match) from exc

    return _emit_native_mul()


def _elaborate(source, top, opts, work, cache):
    script = (
        f"read_verilog -sv input.v\nhierarchy -check -top {top}\nproc\nflatten\n"
        f"memory_map\n{opts}\nwrite_json ir.json"
    )
    ir_file = work / "ir.json"
    cacheable = cache is not None and not _EXTERNAL_RTL.search(source)
    key = (script, source)
    if cacheable and key in cache:
        data = cache[key]
        ir_file.write_bytes(data)
        (work / "elab.ys").write_text(script, encoding="utf-8")
        (work / "elab.log").write_text("Reused elaboration from this optimization run.\n", encoding="utf-8")
    else:
        run_yosys(script, work, name="elab")
        data = ir_file.read_bytes()
    doc = json.loads(data)
    if cacheable:
        cache[key] = data
    return doc


_EXPLICIT_XZ_RE = re.compile(r"\b\d*'[bBhHdD][0-9a-fA-F_]*[xXzZ]|\bcase[xz]\b")

# Minimal ABC aliases required by `&deepsyn` / `&syn2` / `&syn3` / `&syn4` / `&sopb`
# when `abc.rc` is absent (e.g. Yosys 0.33).
ABC_DEEPSYN_RC = (
    "alias b balance\n"
    "alias rw rewrite\n"
    "alias rwz rewrite -z\n"
    "alias rf refactor\n"
    "alias rfz refactor -z\n"
    "alias rs resub\n"
    'alias resyn2 "b; rw; rf; b; rw; rwz; b; rfz; rwz; b"\n'
    'alias resyn2rs "b; rs -K 6; rw; rs -K 6 -N 2; rf; rs -K 8; b; rs -K 8 -N 2; '
    'rw; rs -K 10; rwz; rs -K 10 -N 2; b; rs -K 12; rfz; rs -K 12 -N 2; rwz; b"\n'
    'alias compress2rs "b -l; rs -K 6 -l; rw -l; rs -K 6 -N 2 -l; rf -l; rs -K 8 -l; '
    'b -l; rs -K 8 -N 2 -l; rw -l; rs -K 10 -l; rwz -l; rs -K 10 -N 2 -l; '
    'b -l; rs -K 12 -l; rfz -l; rs -K 12 -N 2 -l; rwz -l; b -l"\n'
)

XSAFE_RECIPES = {
    "xsafe-share": "opt -full\nshare -aggressive\nopt -full\nclean",
    "xsafe-simple-gates": 'techmap\nopt -fast\nabc -g simple -script "+strash; dch; map -B 0.9"\nopt_clean',
    "xsafe-deepsyn": 'techmap\nopt -fast\nabc -g aig -script "+source abc.rc; &get -n; &st; &deepsyn -I 4 -J 30 -T 2; &put"\nopt_clean',
    "xsafe-deepsyn-3": 'techmap\nopt -fast\nabc -g aig -script "+source abc.rc; &get -n; &st; &deepsyn -I 6 -J 50 -T 3 -S 3; &put; strash; balance"\nopt_clean',
    "xsafe-level-aig": 'techmap\nopt -fast\nabc -g aig -script "+strash; rewrite -l; refactor -l; rewrite -z -l; refactor -z -l; rewrite -l"\nopt_clean',
    "xsafe-dc2-bal-rw": 'techmap\nopt -fast\nabc -g aig -script "+strash; dc2; balance; rewrite -l; balance"\nopt_clean',
    "xsafe-simple-bal": 'techmap\nopt -fast\nabc -g simple -script "+strash; balance; rewrite -l; refactor -l; balance; dch; map -B 0.0"\nopt_clean',
    "xsafe-deep-simp": 'techmap\nopt -fast\nabc -g simple -script "+source abc.rc; &get -n; &st; &deepsyn -I 4 -J 30 -T 2 -A 100 -S 2; &put; strash; balance; dch; map -B 0.0"\nopt_clean',
    "xsafe-gates-bal": 'techmap\nopt -fast\nabc -g gates -script "+strash; balance; rewrite -l; refactor -l; balance"\nopt_clean',
    "xsafe-aig-rw-rf-bal": 'techmap\nopt -fast\nabc -g aig -script "+strash; rewrite -l; refactor -l; balance; rewrite -z -l; balance"\nopt_clean',
    "xsafe-mfs2-dc2-dch9": 'techmap\nopt -fast\nabc -g simple -script "+source abc.rc; strash; dc2 -b; if -K 4; mfs2 -W 4 -e -d; lutpack -S 1; strash; balance; dch; map -B 0.9"\nopt_clean',
    "xsafe-mfs2-dch-b09": 'techmap\nopt -fast\nabc -g simple -script "+source abc.rc; strash; if -K 4; mfs2 -W 4 -e -d; lutpack -S 1; strash; balance; dch; map -B 0.9"\nopt_clean',
    "xsafe-mfs2-dch0": 'techmap\nopt -fast\nabc -g simple -script "+source abc.rc; strash; if -K 4; mfs2 -W 4 -e -d; lutpack -S 1; strash; balance; dch; map -B 0.0"\nopt_clean',
    "xsafe-sopb": 'techmap\nopt -fast\nabc -g aig -script "+source abc.rc; &get -n; &st; &sopb -R 0 -C 16; &put; strash; balance"\nopt_clean',
    "xsafe-sopb-dch": 'techmap\nopt -fast\nabc -g simple -script "+source abc.rc; &get -n; &st; &sopb -R 0 -C 16; &put; strash; balance; dch; map -B 0.0"\nopt_clean',
    "xsafe-dch-b0": 'techmap\nopt -fast\nabc -g simple -script "+strash; balance; dch; map -B 0.0"\nopt_clean',
    "xsafe-drwsat": 'techmap\nopt -fast\nabc -g aig -script "+source abc.rc; strash; drwsat -b; balance; rewrite -z -l; balance"\nopt_clean',
    "xsafe-syn2-a": 'techmap\nopt -fast\nabc -g aig -script "+source abc.rc; &get -n; &st; &syn2 -a; &put; strash; balance"\nopt_clean',
    "xsafe-syn3-bal": 'techmap\nopt -fast\nabc -g aig -script "+source abc.rc; &get -n; &st; &syn3; &put; strash; balance"\nopt_clean',
    "xsafe-syn4-bal": 'techmap\nopt -fast\nabc -g aig -script "+source abc.rc; &get -n; &st; &syn4; &put; strash; balance"\nopt_clean',
}


def _minimize_1bit_under_valid(mod, cin_bit, valid_bit, pb, max_vars=8, allow_zero_dc=False):
    """Minimize a 1-bit 2-state control cone `cin_bit` using `!valid_bit` as exact EXDC.

    Safe in IEEE 1364 4-state logic whenever the consumer is masked by `valid_bit ? expr : 'x'`.
    When `allow_zero_dc=True` (e.g. simplifying `valid_bit` itself with `valid_bit="1"`), runs
    exact 2-state minimization over <= 8 support variables. Uses bit-parallel truth tables with
    recursive Shannon mux factoring and exact Quine-McCluskey prime implicant covers.
    """
    if not isinstance(cin_bit, int) or (valid_bit != "1" and not isinstance(valid_bit, int)):
        return None
    drivers = {}
    for cn, cell in mod["cells"].items():
        dirs = cell.get("port_directions", {})
        for port, bits in cell.get("connections", {}).items():
            if dirs.get(port) == "output":
                for b in bits:
                    if isinstance(b, int):
                        drivers[b] = (cn, cell)
    supported_1 = {"$not", "$pos", "$buf", "$logic_not"}
    supported_2 = {"$and", "$or", "$xor", "$xnor", "$logic_and", "$logic_or"}
    supported_red = {"$reduce_or", "$reduce_bool", "$reduce_and", "$reduce_xor"}
    supported_cmp = {"$eq", "$ne"}

    var_bits = []
    var_idx = {}

    def _trace(bit, seen_set, max_collect=None):
        if bit in ("0", "1"):
            return True
        if bit in ("x", "z") or not isinstance(bit, int):
            return False
        info = drivers.get(bit)
        if info is None:
            if bit not in var_idx:
                if len(var_bits) >= max_vars:
                    return False
                var_idx[bit] = len(var_bits)
                var_bits.append(bit)
            return True
        cn, cell = info
        if cn in seen_set:
            return False
        kind = cell["type"]
        conns = cell["connections"]
        if kind in supported_1 and len(conns.get("Y", [])) == 1:
            next_seen = seen_set | {cn}
            if max_collect is not None:
                max_collect.add(cn)
            return _trace(conns["A"][0], next_seen, max_collect) if kind != "$logic_not" else all(
                _trace(b, next_seen, max_collect) for b in conns.get("A", [])
            )
        if kind in supported_2 and len(conns.get("Y", [])) == 1:
            next_seen = seen_set | {cn}
            if max_collect is not None:
                max_collect.add(cn)
            if kind in ("$logic_and", "$logic_or"):
                return all(_trace(b, next_seen, max_collect) for b in conns.get("A", []) + conns.get("B", []))
            return _trace(conns["A"][0], next_seen, max_collect) and _trace(conns["B"][0], next_seen, max_collect)
        if kind in supported_red and len(conns.get("Y", [])) == 1:
            next_seen = seen_set | {cn}
            if max_collect is not None:
                max_collect.add(cn)
            return all(_trace(b, next_seen, max_collect) for b in conns.get("A", []))
        if kind in supported_cmp and len(conns.get("Y", [])) == 1:
            next_seen = seen_set | {cn}
            if max_collect is not None:
                max_collect.add(cn)
            return all(_trace(b, next_seen, max_collect) for b in conns.get("A", []) + conns.get("B", []))
        if kind in ("$mux", "$pmux") and len(conns.get("Y", [])) == 1:
            next_seen = seen_set | {cn}
            if max_collect is not None:
                max_collect.add(cn)
            return all(
                _trace(b, next_seen, max_collect)
                for port in ("A", "B", "S")
                for b in conns.get(port, [])
            )
        if bit not in var_idx:
            if len(var_bits) >= max_vars:
                return False
            var_idx[bit] = len(var_bits)
            var_bits.append(bit)
        return True

    orig_cin_cells = set()
    if not _trace(cin_bit, frozenset(), orig_cin_cells):
        return None
    if not _trace(valid_bit, frozenset(), None):
        return None
    n = len(var_bits)
    if n == 0 or n > max_vars:
        return None
    rows = 1 << n
    full = (1 << rows) - 1
    var_masks = []
    for i in range(n):
        m = 0
        bit_mask = 1 << i
        for r in range(rows):
            if r & bit_mask:
                m |= 1 << r
        var_masks.append(m)

    memo = {}

    def _eval(bit):
        if bit == "0":
            return 0
        if bit == "1":
            return full
        if bit in var_idx:
            return var_masks[var_idx[bit]]
        if bit in memo:
            return memo[bit]
        _, cell = drivers[bit]
        kind = cell["type"]
        conns = cell["connections"]
        if kind in ("$pos", "$buf"):
            val = _eval(conns["A"][0])
        elif kind == "$not":
            val = full ^ _eval(conns["A"][0])
        elif kind == "$logic_not":
            acc = 0
            for b in conns["A"]:
                acc |= _eval(b)
            val = full ^ acc
        elif kind == "$and":
            val = _eval(conns["A"][0]) & _eval(conns["B"][0])
        elif kind == "$or":
            val = _eval(conns["A"][0]) | _eval(conns["B"][0])
        elif kind == "$xor":
            val = _eval(conns["A"][0]) ^ _eval(conns["B"][0])
        elif kind == "$xnor":
            val = full ^ (_eval(conns["A"][0]) ^ _eval(conns["B"][0]))
        elif kind == "$logic_and":
            aa = 0
            for b in conns["A"]:
                aa |= _eval(b)
            bb = 0
            for b in conns["B"]:
                bb |= _eval(b)
            val = aa & bb
        elif kind == "$logic_or":
            val = 0
            for b in conns["A"] + conns["B"]:
                val |= _eval(b)
        elif kind in ("$reduce_or", "$reduce_bool"):
            val = 0
            for b in conns["A"]:
                val |= _eval(b)
        elif kind == "$reduce_and":
            val = full
            for b in conns["A"]:
                val &= _eval(b)
        elif kind == "$reduce_xor":
            val = 0
            for b in conns["A"]:
                val ^= _eval(b)
        elif kind in ("$eq", "$ne"):
            aa, bb = conns["A"], conns["B"]
            mw = max(len(aa), len(bb))
            pa = (list(aa) + ["0"] * mw)[:mw]
            pb_l = (list(bb) + ["0"] * mw)[:mw]
            diff = 0
            for x, y in zip(pa, pb_l):
                diff |= _eval(x) ^ _eval(y)
            val = diff if kind == "$ne" else (full ^ diff)
        elif kind == "$mux":
            s = _eval(conns["S"][0])
            val = (s & _eval(conns["B"][0])) | ((full ^ s) & _eval(conns["A"][0]))
        elif kind == "$pmux":
            any_s = 0
            val = 0
            for sb, bb in zip(conns["S"], conns["B"]):
                sm = _eval(sb)
                any_s |= sm
                val |= sm & _eval(bb)
            val |= (full ^ any_s) & _eval(conns["A"][0])
        else:
            raise ValueError(f"Unsupported cell {kind}")
        memo[bit] = val
        return val

    cin_mask = _eval(cin_bit)
    valid_mask = _eval(valid_bit)
    dc_global = full & ~valid_mask
    if dc_global == 0 and not allow_zero_dc:
        return None

    def _qm_cover(on_m, off_m, active):
        if on_m == 0:
            return ("const", "0"), 0
        if off_m == 0:
            return ("const", "1"), 0
        if not active or len(active) > 5:
            return None
        k = len(active)
        n_sub = 1 << k
        sub_on = set()
        sub_dc = set()
        for sm in range(n_sub):
            rmask = full
            for j, vi in enumerate(active):
                rmask &= var_masks[vi] if (sm >> j) & 1 else (full ^ var_masks[vi])
            has_on = bool(rmask & on_m)
            has_off = bool(rmask & off_m)
            if has_on and has_off:
                return None
            if has_on:
                sub_on.add(sm)
            elif not has_off:
                sub_dc.add(sm)
        cur = {(m, 0) for m in (sub_on | sub_dc)}
        primes = set()
        while cur:
            nxt = set()
            used = set()
            by_pop = {}
            for val, dmask in cur:
                by_pop.setdefault((val.bit_count(), dmask), []).append(val)
            for (pc, dmask), vals in by_pop.items():
                other = by_pop.get((pc + 1, dmask), [])
                for v1 in vals:
                    for v2 in other:
                        diff = v1 ^ v2
                        if diff and (diff & (diff - 1)) == 0:
                            nxt.add((v1 & ~diff, dmask | diff))
                            used.add((v1, dmask))
                            used.add((v2, dmask))
            primes.update(cur - used)
            cur = nxt

        def _covers(im, m):
            val, dmask = im
            return ((m ^ val) & ~dmask) == 0

        uncovered = set(sub_on)
        chosen = []
        im_cov = {im: {m for m in sub_on if _covers(im, m)} for im in primes}
        while uncovered:
            best = max(primes, key=lambda im: (len(im_cov[im] & uncovered), im[1].bit_count()))
            chosen.append(best)
            uncovered -= im_cov[best]
        term_asts = []
        cost = 0
        for val, dmask in chosen:
            lits = []
            for j, vi in enumerate(active):
                if (dmask >> j) & 1:
                    continue
                if (val >> j) & 1:
                    lits.append(("var", vi))
                else:
                    lits.append(("not", ("var", vi)))
                    cost += 1
            if not lits:
                return ("const", "1"), 0
            node = lits[0]
            for nxt_l in lits[1:]:
                node = ("and", node, nxt_l)
                cost += 1
            term_asts.append(node)
        root = term_asts[0]
        for ta in term_asts[1:]:
            root = ("or", root, ta)
            cost += 1
        return root, cost

    def _synth(domain, active, depth):
        on = domain & cin_mask
        off = domain & valid_mask & ~cin_mask
        if on == 0:
            return ("const", "0"), 0
        if off == 0:
            return ("const", "1"), 0
        best_ast, best_cost = None, 10**9

        def _ast_depth(node):
            kind = node[0]
            if kind in ("const", "var"):
                return 0
            if kind == "not":
                return 1 + _ast_depth(node[1])
            if kind == "mux":
                return 1 + max(_ast_depth(node[1]), _ast_depth(node[2]), _ast_depth(node[3]))
            return 1 + max(_ast_depth(node[1]), _ast_depth(node[2]))

        def _try(ast, cost):
            nonlocal best_ast, best_cost
            key = (cost, _ast_depth(ast))
            if best_ast is None or key < best_cost:
                best_ast, best_cost = ast, key

        best_cost = (10**9, 10**9)

        for vi in active:
            vm = var_masks[vi]
            nvm = full ^ vm
            if not (on & nvm) and not (off & vm):
                return ("var", vi), 0
            if not (on & vm) and not (off & nvm):
                _try(("not", ("var", vi)), 1)
        if best_cost[0] <= 1:
            return best_ast, best_cost[0]

        if len(active) <= 5:
            for i in range(len(active)):
                vi = active[i]
                mi = var_masks[vi]
                for j in range(i + 1, len(active)):
                    vj = active[j]
                    mj = var_masks[vj]
                    xr = mi ^ mj
                    if not (on & (full ^ xr)) and not (off & xr):
                        _try(("xor", ("var", vi), ("var", vj)), 1)
                    if not (on & xr) and not (off & (full ^ xr)):
                        _try(("xnor", ("var", vi), ("var", vj)), 1)
                    an = mi & mj
                    if not (on & (full ^ an)) and not (off & an):
                        _try(("and", ("var", vi), ("var", vj)), 1)
                    orr = mi | mj
                    if not (on & (full ^ orr)) and not (off & orr):
                        _try(("or", ("var", vi), ("var", vj)), 1)

        if len(active) <= 4:
            qm = _qm_cover(on, off, active)
            if qm is not None:
                _try(*qm)

        if depth > 0:
            # General 2-literal bi-decomposition: factor out `g & f'` where `g` is (a|b), (a^b), or (a~^b).
            if len(active) <= 5:
                for i in range(len(active)):
                    mi = var_masks[active[i]]
                    for j in range(i + 1, len(active)):
                        mj = var_masks[active[j]]
                        for op_k, gm in (("or", mi | mj), ("xor", mi ^ mj), ("xnor", full ^ (mi ^ mj))):
                            if not (on & (full ^ gm)) and (off & (full ^ gm)):
                                sub = _synth(domain & gm, active, depth - 1)
                                if sub[0] is not None:
                                    _try(("and", (op_k, ("var", active[i]), ("var", active[j])), sub[0]), sub[1] + 2)

            def _split_score(vi):
                vm = var_masks[vi]
                d1 = domain & vm
                d0 = domain & (full ^ vm)
                if not (d1 & on) and not (d1 & off):
                    return (0, 0)
                if not (d0 & on) and not (d0 & off):
                    return (0, 0)
                dc1 = (d1 & dc_global).bit_count()
                dc0 = (d0 & dc_global).bit_count()
                return (abs(dc1 - dc0), (d1 & valid_mask).bit_count())

            # Textbook EXDC care-set peeling: when one cofactor collapses `!valid` don't-cares
            # much more sharply than the other, peel that selector first before factoring leaves.
            ranked = sorted(active, key=_split_score, reverse=True)
            top_vi = ranked[0] if ranked else None
            if depth == 3 and top_vi is not None and _split_score(top_vi)[0] > 0:
                vm = var_masks[top_vi]
                rest = [x for x in active if x != top_vi]
                t_ast, t_cost = _synth(domain & vm, rest, depth - 1)
                e_ast, e_cost = _synth(domain & (full ^ vm), rest, depth - 1)
                if t_ast is not None and e_ast is not None:
                    if t_ast == e_ast:
                        return t_ast, t_cost
                    return ("mux", ("var", top_vi), t_ast, e_ast), t_cost + e_cost + 1

            for vi in active:
                vm = var_masks[vi]
                nvm = full ^ vm
                rest = [x for x in active if x != vi]
                if not (on & nvm):
                    sub = _synth(domain & vm, rest, depth - 1)
                    if sub[0] is not None:
                        _try(("and", ("var", vi), sub[0]), sub[1] + 1)
                if not (on & vm):
                    sub = _synth(domain & nvm, rest, depth - 1)
                    if sub[0] is not None:
                        _try(("and", ("not", ("var", vi)), sub[0]), sub[1] + 2)
                if not (off & vm):
                    sub = _synth(domain & nvm, rest, depth - 1)
                    if sub[0] is not None:
                        _try(("or", ("var", vi), sub[0]), sub[1] + 1)
                if not (off & nvm):
                    sub = _synth(domain & vm, rest, depth - 1)
                    if sub[0] is not None:
                        _try(("or", ("not", ("var", vi)), sub[0]), sub[1] + 2)

            for vi in ranked[:6]:
                vm = var_masks[vi]
                rest = [x for x in active if x != vi]
                t_ast, t_cost = _synth(domain & vm, rest, depth - 1)
                e_ast, e_cost = _synth(domain & (full ^ vm), rest, depth - 1)
                if t_ast is not None and e_ast is not None:
                    if t_ast == e_ast:
                        _try(t_ast, t_cost)
                    else:
                        _try(("mux", ("var", vi), t_ast, e_ast), t_cost + e_cost + 1)
        return (best_ast, best_cost[0]) if best_ast is not None else (None, 10**9)

    def _cell_gate_cost(cn):
        cc = mod["cells"].get(cn)
        if not cc:
            return 1
        kind = cc["type"]
        conns = cc["connections"]
        if kind == "$pmux":
            return max(1, 2 * len(conns.get("S", [])))
        if kind in ("$eq", "$ne"):
            w_cmp = max(len(conns.get("A", [])), len(conns.get("B", [])))
            return max(1, 2 * w_cmp - 1)
        if kind in ("$reduce_or", "$reduce_bool", "$reduce_and", "$reduce_xor"):
            return max(1, len(conns.get("A", [])) - 1)
        return 1

    orig_cost = sum(_cell_gate_cost(cn) for cn in orig_cin_cells)
    ast, new_cost = _synth(full, list(range(n)), 3)
    if ast is None or new_cost >= max(orig_cost, 1):
        return None

    def _emit(node):
        kind = node[0]
        if kind == "const":
            return node[1]
        if kind == "var":
            return var_bits[node[1]]
        if kind == "not":
            return pb.NOT(_emit(node[1]))
        if kind == "and":
            return pb.AND(_emit(node[1]), _emit(node[2]))
        if kind == "or":
            return pb.OR(_emit(node[1]), _emit(node[2]))
        if kind == "xor":
            return pb.XOR(_emit(node[1]), _emit(node[2]))
        if kind == "xnor":
            return pb.NOT(pb.XOR(_emit(node[1]), _emit(node[2])))
        if kind == "mux":
            sb, tb, eb = _emit(node[1]), _emit(node[2]), _emit(node[3])
            out = pb.new_bit()
            mod["cells"][f"$exdc_mux_{next(pb.ids)}"] = {
                "hide_name": 1,
                "type": "$mux",
                "parameters": {"WIDTH": 1},
                "attributes": {},
                "port_directions": {"A": "input", "B": "input", "S": "input", "Y": "output"},
                "connections": {"A": [eb], "B": [tb], "S": [sb], "Y": [out]},
            }
            return out
        raise ValueError(f"Unknown AST node: {kind}")

    return _emit(ast)


def apply_speculative_late_inc(doc, top):
    """Rewrite unsigned `A + cin` (1-bit non-const carry-in) into `cin ? (A + 1) : A`.

    Moves a late-arriving 1-bit control/rounding signal out of bit 0 of a wide carry chain
    onto a single trailing 2:1 mux stage while computing `A + 1` in parallel.

    Also handles the general 4-state `$pmux` default-'x' case (`A=['x']`, 2-state `B` arms,
    select bus `S`): splits out `valid = |S` and a 2-state `cin_2s` (default `'0'`), computes
    `res_2s = cin_2s ? (A + 1) : A`, and emits `Y = valid ? res_2s : {w{1'bx}}` — strictly
    preserving 4-state `'x'` output on every invalid/default mode!
    """
    mod = doc["modules"][top]
    tainted = _tainted_bits(mod)
    pb = PrefixBuilder(mod)
    drivers = {}
    for cname, cell in mod["cells"].items():
        pdirs = cell.get("port_directions", {})
        for port, bits in cell.get("connections", {}).items():
            if pdirs.get(port) == "output":
                for b in bits:
                    if isinstance(b, int):
                        drivers[b] = (cname, cell)

    def _split_default_x_bit(bit, seen=frozenset()):
        """Recursively split a 1-bit `$mux`/`$pmux` default-'x' cone into `(val_2s, valid)`.

        Strictly preserves 4-state `'x'` equivalence: the returned `valid` is 1 iff the
        original cone evaluates to a definite 2-state value, in which case `val_2s` matches it.
        """
        if bit in ("0", "1"):
            return bit, "1"
        if bit in ("x", "z") or not isinstance(bit, int) or bit in seen:
            return None
        if bit not in tainted:
            return bit, "1"
        info = drivers.get(bit)
        if not info:
            return None
        _, pc = info
        if pc["type"] not in ("$mux", "$pmux"):
            return None
        conns = pc["connections"]
        pa_bits = conns.get("A", [])
        pb_bits = conns.get("B", [])
        ps_bits = conns.get("S", [])
        py_bits = conns.get("Y", [])
        if len(py_bits) != 1 or pa_bits != ["x"] or not ps_bits or len(pb_bits) != len(ps_bits):
            return None
        if any(s in ("x", "z") or (isinstance(s, int) and s in tainted) for s in ps_bits):
            return None
        next_seen = seen | {bit}
        b_2s_list = []
        arm_valids = []
        for s_bit, b_bit in zip(ps_bits, pb_bits):
            sub = _split_default_x_bit(b_bit, next_seen)
            if sub is None:
                return None
            b2s, bv = sub
            b_2s_list.append(b2s)
            arm_valids.append(s_bit if bv == "1" else pb.AND(s_bit, bv))
        valid = arm_valids[0]
        for av in arm_valids[1:]:
            valid = pb.OR(valid, av)
        val_2s = pb.new_bit()
        if pc["type"] == "$mux":
            mod["cells"][f"$specinc_c2s_{next(pb.ids)}"] = {
                "hide_name": 1,
                "type": "$mux",
                "parameters": {"WIDTH": 1},
                "attributes": {},
                "port_directions": {"A": "input", "B": "input", "S": "input", "Y": "output"},
                "connections": {"A": ["0"], "B": b_2s_list, "S": list(ps_bits), "Y": [val_2s]},
            }
        else:
            mod["cells"][f"$specinc_c2s_{next(pb.ids)}"] = {
                "hide_name": 1,
                "type": "$pmux",
                "parameters": dict(pc["parameters"]),
                "attributes": {},
                "port_directions": {"A": "input", "B": "input", "S": "input", "Y": "output"},
                "connections": {"A": ["0"], "B": b_2s_list, "S": list(ps_bits), "Y": [val_2s]},
            }
        return val_2s, valid

    changed = False
    for cname, cell in list(mod["cells"].items()):
        if cell["type"] != "$add" or not _is_unsigned(cell):
            continue
        conns = cell["connections"]
        a, b, y = conns.get("A", []), conns.get("B", []), conns.get("Y", [])
        w = len(y)
        if w < 6:
            continue
        pa, pb_in = _pad_unsigned(a, w), _pad_unsigned(b, w)
        match = None
        for vec_data, vec_cin in ((pa, pb_in), (pb_in, pa)):
            if (
                all(bit == "0" for bit in vec_cin[1:])
                and isinstance(vec_cin[0], int)
                and not all(bit in ("0", "1") for bit in vec_data)
                and not any(bit in ("x", "z") or (isinstance(bit, int) and bit in tainted) for bit in vec_data)
            ):
                cin_bit = vec_cin[0]
                if cin_bit in tainted:
                    split = _split_default_x_bit(cin_bit)
                    if split is not None:
                        match = (vec_data, split[0], split[1])
                else:
                    match = (vec_data, cin_bit, None)
                break
        if match is None:
            continue
        data_bits, cin_2s, valid_bit = match
        if valid_bit is not None:
            simp_cin = _minimize_1bit_under_valid(mod, cin_2s, valid_bit, pb)
            if simp_cin is not None:
                cin_2s = simp_cin
            simp_valid = _minimize_1bit_under_valid(mod, valid_bit, "1", pb, allow_zero_dc=True)
            if simp_valid is not None:
                valid_bit = simp_valid
        inc_bits = [pb.new_bit() for _ in range(w)]
        one_bits = ["1"] + ["0"] * (w - 1)
        mod["cells"][f"$specinc_add_{next(pb.ids)}"] = {
            "hide_name": 1,
            "type": "$add",
            "parameters": {"A_SIGNED": 0, "B_SIGNED": 0, "A_WIDTH": w, "B_WIDTH": w, "Y_WIDTH": w},
            "attributes": {},
            "port_directions": {"A": "input", "B": "input", "Y": "output"},
            "connections": {"A": list(data_bits), "B": one_bits, "Y": inc_bits},
        }
        if valid_bit is None:
            mod["cells"][cname] = {
                "hide_name": 1,
                "type": "$mux",
                "parameters": {"WIDTH": w},
                "attributes": {},
                "port_directions": {"A": "input", "B": "input", "S": "input", "Y": "output"},
                "connections": {"A": list(data_bits), "B": inc_bits, "S": [cin_2s], "Y": list(y)},
            }
        else:
            res_2s = [pb.new_bit() for _ in range(w)]
            mod["cells"][f"$specinc_mux_{next(pb.ids)}"] = {
                "hide_name": 1,
                "type": "$mux",
                "parameters": {"WIDTH": w},
                "attributes": {},
                "port_directions": {"A": "input", "B": "input", "S": "input", "Y": "output"},
                "connections": {"A": list(data_bits), "B": inc_bits, "S": [cin_2s], "Y": res_2s},
            }
            mod["cells"][cname] = {
                "hide_name": 1,
                "type": "$mux",
                "parameters": {"WIDTH": w},
                "attributes": {},
                "port_directions": {"A": "input", "B": "input", "S": "input", "Y": "output"},
                "connections": {"A": ["x"] * w, "B": res_2s, "S": [valid_bit], "Y": list(y)},
            }
        changed = True
    return changed


def apply_late_cin_prefix_inc(doc, top, group_size=3):
    """Rewrite unsigned `A + cin` (1-bit late carry-in) via grouped prefix-AND + XOR.

    Computes `pref[i] = &A[i-1:0]` using only the early data bus `A` (grouped in chunks of
    `group_size` for balanced delay and compact fanout), then injects the late 1-bit `cin`
    at the leaves via `Y[i] = A[i] ^ (pref[i] & cin)`. Eliminates the duplicate `A + 1`
    adder and trailing `W`-bit mux used by speculative incrementers while preserving exact
    4-state `'x'` semantics through `_split_default_x_bit`.
    """
    mod = doc["modules"][top]
    tainted = _tainted_bits(mod)
    pb = PrefixBuilder(mod)
    drivers = {}
    for cname, cell in mod["cells"].items():
        pdirs = cell.get("port_directions", {})
        for port, bits in cell.get("connections", {}).items():
            if pdirs.get(port) == "output":
                for b in bits:
                    if isinstance(b, int):
                        drivers[b] = (cname, cell)

    def _split_default_x_bit(bit, seen=frozenset()):
        if bit in ("0", "1"):
            return bit, "1"
        if bit in ("x", "z") or not isinstance(bit, int) or bit in seen:
            return None
        if bit not in tainted:
            return bit, "1"
        info = drivers.get(bit)
        if not info:
            return None
        _, pc = info
        if pc["type"] not in ("$mux", "$pmux"):
            return None
        conns = pc["connections"]
        pa_bits = conns.get("A", [])
        pb_bits = conns.get("B", [])
        ps_bits = conns.get("S", [])
        py_bits = conns.get("Y", [])
        if len(py_bits) != 1 or pa_bits != ["x"] or not ps_bits or len(pb_bits) != len(ps_bits):
            return None
        if any(s in ("x", "z") or (isinstance(s, int) and s in tainted) for s in ps_bits):
            return None
        next_seen = seen | {bit}
        b_2s_list = []
        arm_valids = []
        for s_bit, b_bit in zip(ps_bits, pb_bits):
            sub = _split_default_x_bit(b_bit, next_seen)
            if sub is None:
                return None
            b2s, bv = sub
            b_2s_list.append(b2s)
            arm_valids.append(s_bit if bv == "1" else pb.AND(s_bit, bv))
        valid = arm_valids[0]
        for av in arm_valids[1:]:
            valid = pb.OR(valid, av)
        val_2s = pb.new_bit()
        mod["cells"][f"$lcpinc_c2s_{next(pb.ids)}"] = {
            "hide_name": 1,
            "type": pc["type"],
            "parameters": {"WIDTH": 1} if pc["type"] == "$mux" else dict(pc["parameters"]),
            "attributes": {},
            "port_directions": {"A": "input", "B": "input", "S": "input", "Y": "output"},
            "connections": {"A": ["0"], "B": b_2s_list, "S": list(ps_bits), "Y": [val_2s]},
        }
        return val_2s, valid

    def _and_all(bits):
        acc = bits[0]
        for b in bits[1:]:
            acc = pb.AND(acc, b)
        return acc

    changed = False
    k = max(2, int(group_size))
    for cname, cell in list(mod["cells"].items()):
        if cell["type"] != "$add" or not _is_unsigned(cell):
            continue
        conns = cell["connections"]
        a, b, y = conns.get("A", []), conns.get("B", []), conns.get("Y", [])
        w = len(y)
        if w < 6:
            continue
        pa, pb_in = _pad_unsigned(a, w), _pad_unsigned(b, w)
        match = None
        for vec_data, vec_cin in ((pa, pb_in), (pb_in, pa)):
            if (
                all(bit == "0" for bit in vec_cin[1:])
                and isinstance(vec_cin[0], int)
                and not all(bit in ("0", "1") for bit in vec_data)
                and not any(bit in ("x", "z") or (isinstance(bit, int) and bit in tainted) for bit in vec_data)
            ):
                cin_bit = vec_cin[0]
                if cin_bit in tainted:
                    split = _split_default_x_bit(cin_bit)
                    if split is not None:
                        match = (vec_data, split[0], split[1])
                else:
                    match = (vec_data, cin_bit, None)
                break
        if match is None:
            continue
        data_bits, cin_2s, valid_bit = match
        if valid_bit is not None:
            simp_cin = _minimize_1bit_under_valid(mod, cin_2s, valid_bit, pb)
            if simp_cin is not None:
                cin_2s = simp_cin
            simp_valid = _minimize_1bit_under_valid(mod, valid_bit, "1", pb, allow_zero_dc=True)
            if simp_valid is not None:
                valid_bit = simp_valid
        n_grp = (w + k - 1) // k
        grp_and = [_and_all(data_bits[g * k : min(w, (g + 1) * k)]) for g in range(n_grp)]
        grp_pref = [grp_and[0]]
        for g in range(1, n_grp):
            grp_pref.append(pb.AND(grp_pref[g - 1], grp_and[g]))
        res_2s = []
        for i in range(w):
            if i == 0:
                pref_i = "1"
            else:
                g, off = i // k, i % k
                if g == 0:
                    pref_i = _and_all(data_bits[:i])
                elif off == 0:
                    pref_i = grp_pref[g - 1]
                else:
                    pref_i = pb.AND(grp_pref[g - 1], _and_all(data_bits[g * k : i]))
            flip_i = cin_2s if pref_i == "1" else pb.AND(pref_i, cin_2s)
            res_2s.append(pb.XOR(data_bits[i], flip_i))
        if valid_bit is None:
            pb.assign_bus(cname, res_2s, y)
        else:
            mod["cells"][cname] = {
                "hide_name": 1,
                "type": "$mux",
                "parameters": {"WIDTH": w},
                "attributes": {},
                "port_directions": {"A": "input", "B": "input", "S": "input", "Y": "output"},
                "connections": {"A": ["x"] * w, "B": res_2s, "S": [valid_bit], "Y": list(y)},
            }
        changed = True
    return changed


def apply_carry_free_add_zero(doc, top):
    """Rewrite unsigned (A + B + cin) == 0 / != 0 via Cortadella-Schmookler carry-free check.

    For W-bit unsigned S = (A + B + cin) mod 2^W:
      S == 0  <==>  for all i in 0..W-1: (A[i] ^ B[i] ^ prev[i]) == 0
    where prev[0] = cin and prev[i] = A[i-1] | B[i-1]. Avoids full carry propagation before
    zero-detection reduction trees while preserving exact 2-state semantics.
    """
    mod = doc["modules"][top]
    tainted = _tainted_bits(mod)
    pb = PrefixBuilder(mod)

    adds_by_out = {}
    for cname, cell in mod["cells"].items():
        if cell["type"] == "$add" and _is_unsigned(cell):
            a, b, y = cell["connections"]["A"], cell["connections"]["B"], cell["connections"]["Y"]
            if len(y) >= 6 and not any(bit in tainted for bit in a + b):
                adds_by_out[tuple(y)] = (cname, cell)

    def resolve_sum(vec):
        t = tuple(vec)
        if t not in adds_by_out:
            return None
        _, c = adds_by_out[t]
        w = len(t)
        a = _pad_unsigned(c["connections"]["A"], w)
        b = _pad_unsigned(c["connections"]["B"], w)
        for vs, vc in ((a, b), (b, a)):
            if all(x == "0" for x in vc[1:]) and tuple(vs) in adds_by_out:
                _, ic = adds_by_out[tuple(vs)]
                return (
                    _pad_unsigned(ic["connections"]["A"], w),
                    _pad_unsigned(ic["connections"]["B"], w),
                    vc[0],
                )
        return a, b, "0"

    changed = False
    for cname, cell in list(mod["cells"].items()):
        ctype = cell["type"]
        conns = cell["connections"]
        if ctype in ("$eq", "$ne"):
            a, b = conns["A"], conns["B"]
            if all(x == "0" for x in b):
                target, is_zero_eq = a, (ctype == "$eq")
            elif all(x == "0" for x in a):
                target, is_zero_eq = b, (ctype == "$eq")
            else:
                continue
        elif ctype in ("$logic_not", "$reduce_or", "$reduce_bool"):
            target = conns["A"]
            is_zero_eq = ctype == "$logic_not"
        else:
            continue

        info = resolve_sum(target)
        if info is None:
            continue
        a_bits, b_bits, cin = info
        errs = [
            pb.XOR(pb.XOR(a_bits[i], b_bits[i]), cin if i == 0 else pb.OR(a_bits[i - 1], b_bits[i - 1]))
            for i in range(len(target))
        ]
        any_nz = pb.new_bit()
        mod["cells"][f"$cfz_or_{next(pb.ids)}"] = {
            "hide_name": 1, "type": "$reduce_or",
            "parameters": {"A_SIGNED": 0, "A_WIDTH": len(errs), "Y_WIDTH": 1},
            "attributes": {}, "port_directions": {"A": "input", "Y": "output"},
            "connections": {"A": errs, "Y": [any_nz]},
        }
        out_bit = pb.NOT(any_nz) if is_zero_eq else any_nz
        cy = conns["Y"]
        pb.assign_bus(cname, [out_bit] + ["0"] * (len(cy) - 1), cy)
        changed = True
    return changed


def generate_rtlil_candidate(source_for_elab, original_source, top, mode, work_dir, *, elaboration_cache=None):
    """Run an RTLIL arithmetic or X-safe ABC subcircuit recipe and emit wrapped Verilog."""
    top = check_top(top)
    work = Path(work_dir)
    work.mkdir(parents=True, exist_ok=True)
    # Earlier local rewrites may have reshaped the cone; recognize against the original graph.
    magnitude_mode = mode in ("share-carry-borrow", "share-borrow-compare")
    if mode == "shared-shift-decode" or magnitude_mode:
        source_for_elab = original_source
    (work / "input.v").write_text(source_for_elab, encoding="utf-8")
    internal = f"{top}__mapped"

    abc_deepsyn_rc = ABC_DEEPSYN_RC

    if mode == "shared-shift-decode":
        from src.optimizer.shift_decode import shared_shift_decode, shift_ports

        ports = shift_ports(original_source, top)
        doc = _elaborate(original_source, top, _KEEP_UNDEFINED, work, elaboration_cache)
        return shared_shift_decode(doc["modules"][top], *ports)

    if magnitude_mode:
        from src.optimizer.carry_borrow import candidate, ports_for_arithmetic

        spec = ports_for_arithmetic(original_source, top)
        if _EXPLICIT_XZ_RE.search(uncomment(original_source)):
            raise ValueError("Explicit unknowns in arithmetic input")
        doc = _elaborate(original_source, top, _KEEP_UNDEFINED, work, elaboration_cache)
        return candidate(
            doc["modules"][top], spec, original_source, top, parallel=mode == "share-borrow-compare"
        )

    if mode == "native-multiplier":
        doc = _elaborate(source_for_elab, top, _KEEP_UNDEFINED, work, elaboration_cache)
        return _native_multiplier(doc, original_source, top)

    if mode == "mux-mul-share":
        from src.optimizer.mux_sharing import apply_mux_resource_sharing

        # Elaborate with `_KEEP_UNDEFINED` BEFORE `opt_share` splits clean `$pmux` trees!
        doc = _elaborate(source_for_elab, top, _KEEP_UNDEFINED, work, elaboration_cache)
        if not apply_mux_resource_sharing(doc, top):
            raise ValueError("No matching mux/pmux multiplier structures for mux-mul-share")
        (work / "opt.json").write_text(json.dumps(doc), encoding="utf-8")
        run_yosys(
            f"read_json opt.json\n{_KEEP_UNDEFINED}\nopt_clean\nrename {top} {internal}\nwrite_verilog -noattr mapped.v",
            work, name="emit",
        )
        netlist = (work / "mapped.v").read_text(encoding="utf-8")
        return _wrap_parameterized_netlist(original_source, top, internal, netlist)

    if mode == "mcm-share":
        from src.optimizer.mcm_opt import apply_mcm_sharing

        elab_opts = _KEEP_UNDEFINED if _EXPLICIT_XZ_RE.search(uncomment(source_for_elab)) else "opt -full"
        doc = _elaborate(source_for_elab, top, elab_opts, work, elaboration_cache)
        if not apply_mcm_sharing(doc, top):
            raise ValueError("No matching shared constant-multiply structures for mcm-share")
        (work / "opt.json").write_text(json.dumps(doc), encoding="utf-8")
        run_yosys(
            f"read_json opt.json\n{_KEEP_UNDEFINED}\nopt_clean\nrename {top} {internal}\nwrite_verilog -noattr mapped.v",
            work, name="emit",
        )
        netlist = (work / "mapped.v").read_text(encoding="utf-8")
        return _wrap_parameterized_netlist(original_source, top, internal, netlist)

    if mode == "egglog-eqsat":
        from src.optimizer.egglog_eqsat import apply_egglog_eqsat

        elab_opts = _KEEP_UNDEFINED if _EXPLICIT_XZ_RE.search(uncomment(source_for_elab)) else "opt -full"
        doc = _elaborate(source_for_elab, top, elab_opts, work, elaboration_cache)
        if not apply_egglog_eqsat(doc, top):
            raise ValueError("No matching word-level structures for egglog-eqsat")
        (work / "opt.json").write_text(json.dumps(doc), encoding="utf-8")
        run_yosys(
            f"read_json opt.json\n{_KEEP_UNDEFINED}\nopt_clean\nrename {top} {internal}\nwrite_verilog -noattr mapped.v",
            work, name="emit",
        )
        netlist = (work / "mapped.v").read_text(encoding="utf-8")
        return _wrap_parameterized_netlist(original_source, top, internal, netlist)

    if mode in ("speculative-late-inc", "late-cin-prefix-inc"):
        doc = _elaborate(source_for_elab, top, _KEEP_UNDEFINED, work, elaboration_cache)
        fn = apply_speculative_late_inc if mode == "speculative-late-inc" else apply_late_cin_prefix_inc
        if not fn(doc, top):
            raise ValueError(f"No matching late-carry-in incrementers for {mode}")
        (work / "opt.json").write_text(json.dumps(doc), encoding="utf-8")
        run_yosys(
            f"read_json opt.json\n{_KEEP_UNDEFINED}\nrename {top} {internal}\nwrite_verilog -noattr mapped.v",
            work, name="emit",
        )
        netlist = (work / "mapped.v").read_text(encoding="utf-8")
        return _wrap_parameterized_netlist(original_source, top, internal, netlist)

    if mode == "cfz-brent-kung":
        elab_opts = _KEEP_UNDEFINED if _EXPLICIT_XZ_RE.search(uncomment(source_for_elab)) else "opt -full"
        doc = _elaborate(source_for_elab, top, elab_opts, work, elaboration_cache)
        c1 = apply_carry_free_add_zero(doc, top)
        c2 = apply_sklansky_arithmetic(doc, top, fuse_cmp_sub=True, replace_adders=True, topology="brent-kung")
        if not (c1 or c2):
            raise ValueError("No matching arithmetic structures for cfz-brent-kung")
        (work / "opt.json").write_text(json.dumps(doc), encoding="utf-8")
        run_yosys(
            f"read_json opt.json\n{_KEEP_UNDEFINED}\nopt_clean\nrename {top} {internal}\nwrite_verilog -noattr mapped.v",
            work, name="emit",
        )
        netlist = (work / "mapped.v").read_text(encoding="utf-8")
        return _wrap_parameterized_netlist(original_source, top, internal, netlist)

    if mode == "cfz-deepsyn":
        elab_opts = _KEEP_UNDEFINED if _EXPLICIT_XZ_RE.search(uncomment(source_for_elab)) else "opt -full"
        doc = _elaborate(source_for_elab, top, elab_opts, work, elaboration_cache)
        if not apply_carry_free_add_zero(doc, top):
            raise ValueError("No matching arithmetic structures for cfz-deepsyn")
        (work / "abc.rc").write_text(abc_deepsyn_rc, encoding="utf-8")
        deepsyn_cmd = 'techmap\nopt -fast\nabc -g aig -script "+source abc.rc; &get -n; &st; &deepsyn -I 4 -J 30 -T 2; &put"\nopt_clean'
        submod = f"{top}__core2s"
        if partition_2state_subcircuit(doc, top, submod):
            post = (
                f"cd {submod}\n{deepsyn_cmd}\ncd ..\n"
                f"hierarchy -top {top}\nflatten\nopt_expr -keepdc\nopt_merge\nopt_clean"
            )
        else:
            post = f"{_KEEP_UNDEFINED}\n{deepsyn_cmd}"
        (work / "opt.json").write_text(json.dumps(doc), encoding="utf-8")
        run_yosys(
            f"read_json opt.json\n{post}\nrename {top} {internal}\nwrite_verilog -noattr mapped.v",
            work, name="emit",
        )
        netlist = (work / "mapped.v").read_text(encoding="utf-8")
        return _wrap_parameterized_netlist(original_source, top, internal, netlist)

    if mode.startswith("cmp-sub-"):
        from src.optimizer.strategy_executor import NAMED_CMP_SUB_PLANS, execute_cmp_sub_plan

        plan = NAMED_CMP_SUB_PLANS.get(mode)
        if plan is None:
            raise ValueError(f"Unknown cmp_sub plan recipe: {mode}")
        code, _, _ = execute_cmp_sub_plan(
            source_for_elab, original_source, top, plan, work,
            elaboration_cache=elaboration_cache, min_stages=2,
        )
        return code

    if mode in (
        "addsub-mux-share", "hybrid-cmp-sub", "sklansky-arith",
        "sklansky-level-opt", "brent-kung-arith", "kogge-stone-arith",
    ):
        elab_opts = "opt -full" if mode == "addsub-mux-share" else _KEEP_UNDEFINED
        doc = _elaborate(source_for_elab, top, elab_opts, work, elaboration_cache)
        changed = False
        if mode == "addsub-mux-share":
            changed = apply_addsub_mux_sharing(doc, top, use_sklansky=False)
            if not changed:
                changed = apply_addsub_mux_sharing(doc, top, use_sklansky=True)
        elif mode == "hybrid-cmp-sub":
            changed = apply_hybrid_cmp_sub(doc, top)
        elif mode in ("sklansky-arith", "sklansky-level-opt"):
            c1 = apply_addsub_mux_sharing(doc, top, use_sklansky=True)
            c2 = apply_sklansky_arithmetic(doc, top, fuse_cmp_sub=True, replace_adders=True, topology="sklansky")
            changed = c1 or c2
        elif mode == "brent-kung-arith":
            changed = apply_sklansky_arithmetic(doc, top, fuse_cmp_sub=True, replace_adders=True, topology="brent-kung")
        elif mode == "kogge-stone-arith":
            changed = apply_sklansky_arithmetic(doc, top, fuse_cmp_sub=True, replace_adders=True, topology="kogge-stone")
        if not changed:
            raise ValueError(f"No matching arithmetic structures for {mode}")
        submod = f"{top}__core2s"
        post = _KEEP_UNDEFINED
        if mode == "sklansky-level-opt" and partition_2state_subcircuit(doc, top, submod):
            post = (
                f"cd {submod}\ntechmap\nopt -fast\n"
                'abc -g aig -script "+strash; rewrite -l; refactor -l; rewrite -z -l; refactor -z -l; rewrite -l"\n'
                f"opt_clean\ncd ..\nhierarchy -top {top}\nflatten\nopt_expr -keepdc\nopt_merge\nopt_clean"
            )
        (work / "opt.json").write_text(json.dumps(doc), encoding="utf-8")
        run_yosys(
            f"read_json opt.json\n{post}\nrename {top} {internal}\nwrite_verilog -noattr mapped.v",
            work, name="emit"
        )
        netlist = (work / "mapped.v").read_text(encoding="utf-8")
        return _wrap_parameterized_netlist(original_source, top, internal, netlist)

    # X-safe gate-level subcircuit synthesis (@abc_optimized):
    recipes = XSAFE_RECIPES
    if mode not in recipes:
        raise ValueError(f"Unknown RTLIL synthesis recipe: {mode}")
    if "source abc.rc" in recipes[mode]:
        (work / "abc.rc").write_text(abc_deepsyn_rc, encoding="utf-8")
    doc = _elaborate(source_for_elab, top, _KEEP_UNDEFINED, work, elaboration_cache)
    mod = doc["modules"][top]
    tainted = _tainted_bits(mod)
    has_seq = any(SEQ_CELL_RE.fullmatch(c["type"]) for c in mod["cells"].values())
    seq_direct_modes = (
        "xsafe-share", "xsafe-simple-gates", "xsafe-dc2-bal-rw",
        "xsafe-simple-bal", "xsafe-deep-simp",
    )
    if not tainted and (mode in seq_direct_modes or not has_seq):
        # Preserve native word-level width information when pure combinational or running share!
        run_yosys(
            f"read_verilog -sv input.v\nhierarchy -check -top {top}\nproc\nflatten\n"
            f"opt_expr\nopt_clean\n{recipes[mode]}\nrename {top} {internal}\nwrite_verilog -noattr mapped.v",
            work, name="emit"
        )
    else:
        submod = f"{top}__core2s"
        if not partition_2state_subcircuit(doc, top, submod, protect_unreset_flags=has_seq):
            raise ValueError(f"No 2-state combinational core to optimize for {mode}")
        (work / "part.json").write_text(json.dumps(doc), encoding="utf-8")
        run_yosys(
            f"read_json part.json\ncd {submod}\n{recipes[mode]}\ncd ..\n"
            f"hierarchy -top {top}\nflatten\nopt_expr -keepdc\nopt_merge\nopt_clean\n"
            f"rename {top} {internal}\nwrite_verilog -noattr mapped.v",
            work, name="emit"
        )
    netlist = (work / "mapped.v").read_text(encoding="utf-8")
    return _wrap_parameterized_netlist(original_source, top, internal, netlist)
