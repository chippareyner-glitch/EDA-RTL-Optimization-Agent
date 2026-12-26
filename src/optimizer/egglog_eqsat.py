"""ROVER-inspired word-level equality saturation pass via `egglog` (Rust e-graph engine).

Operates strictly on untainted 2-state combinational word-level cones extracted from Yosys
RTLIL JSON (`$add`, `$sub`, `$mul`, `$shl`, `$and`, `$or`, `$xor`, `$not`, `$mux`, and
`$eq`/`$ne` against zero). Rewrites preserve exact modulo-2^W semantics and bit widths, and
only commit roots whose Nangate45-inspired extracted cost strictly decreases.
"""

from __future__ import annotations

import ast
from itertools import count
from typing import Any

from src.optimizer.rtlil_arith import _is_unsigned, _tainted_bits

try:
    from egglog import EGraph, Expr, StringLike, i64Like, method, rewrite

    _EGGLOG_AVAILABLE = True
except ImportError:
    _EGGLOG_AVAILABLE = False


# Nangate45-inspired word-level operator costs for extraction.
OP_COSTS = {
    "var": 1,
    "const": 1,
    "shl": 1,
    "bnot": 2,
    "band": 4,
    "bor": 4,
    "bxor": 5,
    "mux": 8,
    "add": 12,
    "sub": 12,
    "mul": 80,
}

# Exact constant-multiply shift-add / CSD rewrites (modulo 2^W, valid for both unsigned & signed).
_CONST_MUL_SHIFTS = (
    (3, "add", 1, 0),
    (5, "add", 2, 0),
    (6, "add", 2, 1),
    (7, "sub", 3, 0),
    (9, "add", 3, 0),
    (10, "add", 3, 1),
    (12, "add", 3, 2),
    (14, "sub", 4, 1),
    (15, "sub", 4, 0),
    (17, "add", 4, 0),
    (31, "sub", 5, 0),
    (63, "sub", 6, 0),
    (65, "add", 6, 0),
    (127, "sub", 7, 0),
    (129, "add", 7, 0),
    (255, "sub", 8, 0),
)

_CONST_MUL_3TERM = (
    (11, 3, "add", 1, "add", 0),
    (13, 3, "add", 2, "add", 0),
)

_MAX_NODES_PER_CONE = 48
_MAX_DEPTH = 10


def is_available() -> bool:
    return _EGGLOG_AVAILABLE


def _const_bits_to_int(bits: list) -> int | None:
    """Decode LSB-first constant bit vector to unsigned int, or None if non-constant/x/z."""
    val = 0
    for i, b in enumerate(bits):
        if b == "1":
            val |= 1 << i
        elif b != "0":
            return None
    return val


def _int_to_const_bits(val: int, width: int) -> list[str]:
    """Encode non-negative integer as exact LSB-first width-bit Yosys constant list."""
    return ["1" if ((val >> i) & 1) else "0" for i in range(width)]


if _EGGLOG_AVAILABLE:

    class RtlWord(Expr):
        @method(cost=OP_COSTS["var"])
        def __init__(self, name: StringLike) -> None: ...

        @method(cost=OP_COSTS["const"])
        @classmethod
        def const(cls, v: i64Like) -> "RtlWord": ...

        @method(cost=OP_COSTS["add"])
        @classmethod
        def add(cls, a: "RtlWord", b: "RtlWord") -> "RtlWord": ...

        @method(cost=OP_COSTS["sub"])
        @classmethod
        def sub(cls, a: "RtlWord", b: "RtlWord") -> "RtlWord": ...

        @method(cost=OP_COSTS["mul"])
        @classmethod
        def mul(cls, a: "RtlWord", b: "RtlWord") -> "RtlWord": ...

        @method(cost=OP_COSTS["shl"])
        @classmethod
        def shl(cls, a: "RtlWord", k: i64Like) -> "RtlWord": ...

        @method(cost=OP_COSTS["band"])
        @classmethod
        def band(cls, a: "RtlWord", b: "RtlWord") -> "RtlWord": ...

        @method(cost=OP_COSTS["bor"])
        @classmethod
        def bor(cls, a: "RtlWord", b: "RtlWord") -> "RtlWord": ...

        @method(cost=OP_COSTS["bxor"])
        @classmethod
        def bxor(cls, a: "RtlWord", b: "RtlWord") -> "RtlWord": ...

        @method(cost=OP_COSTS["bnot"])
        @classmethod
        def bnot(cls, a: "RtlWord") -> "RtlWord": ...

        @method(cost=OP_COSTS["mux"])
        @classmethod
        def mux(cls, s: "RtlWord", a: "RtlWord", b: "RtlWord") -> "RtlWord": ...


def _build_egraph() -> "EGraph":
    eg = EGraph()

    @eg.register
    def _rules(a: RtlWord, b: RtlWord, c: RtlWord, s: RtlWord):
        # Commutativity
        yield rewrite(RtlWord.add(a, b)).to(RtlWord.add(b, a))
        yield rewrite(RtlWord.mul(a, b)).to(RtlWord.mul(b, a))
        yield rewrite(RtlWord.band(a, b)).to(RtlWord.band(b, a))
        yield rewrite(RtlWord.bor(a, b)).to(RtlWord.bor(b, a))
        yield rewrite(RtlWord.bxor(a, b)).to(RtlWord.bxor(b, a))

        # Identities & annihilators
        yield rewrite(RtlWord.add(a, RtlWord.const(0))).to(a)
        yield rewrite(RtlWord.sub(a, RtlWord.const(0))).to(a)
        yield rewrite(RtlWord.sub(a, a)).to(RtlWord.const(0))
        yield rewrite(RtlWord.mul(a, RtlWord.const(0))).to(RtlWord.const(0))
        yield rewrite(RtlWord.mul(a, RtlWord.const(1))).to(a)
        yield rewrite(RtlWord.bnot(RtlWord.bnot(a))).to(a)
        yield rewrite(RtlWord.bxor(a, a)).to(RtlWord.const(0))
        yield rewrite(RtlWord.bxor(a, RtlWord.const(0))).to(a)
        yield rewrite(RtlWord.band(a, a)).to(a)
        yield rewrite(RtlWord.band(a, RtlWord.const(0))).to(RtlWord.const(0))
        yield rewrite(RtlWord.bor(a, a)).to(a)
        yield rewrite(RtlWord.bor(a, RtlWord.const(0))).to(a)

        # Add/Sub cancellation
        yield rewrite(RtlWord.sub(RtlWord.add(a, b), b)).to(a)
        yield rewrite(RtlWord.add(RtlWord.sub(a, b), b)).to(a)
        yield rewrite(RtlWord.sub(a, RtlWord.sub(a, b))).to(b)

        # Factoring / distributivity (ROVER-style)
        yield rewrite(RtlWord.add(RtlWord.mul(a, b), RtlWord.mul(a, c))).to(
            RtlWord.mul(a, RtlWord.add(b, c))
        )
        yield rewrite(RtlWord.sub(RtlWord.mul(a, b), RtlWord.mul(a, c))).to(
            RtlWord.mul(a, RtlWord.sub(b, c))
        )

        # Constant-multiply shift-add / CSD strength reduction (modulo 2^W)
        for mult, op, sh1, sh2 in _CONST_MUL_SHIFTS:
            rhs = a if sh2 == 0 else RtlWord.shl(a, sh2)
            lhs = RtlWord.shl(a, sh1)
            target = RtlWord.add(lhs, rhs) if op == "add" else RtlWord.sub(lhs, rhs)
            yield rewrite(RtlWord.mul(a, RtlWord.const(mult))).to(target)
        for mult, sh1, op1, sh2, op2, sh3 in _CONST_MUL_3TERM:
            t1 = RtlWord.shl(a, sh1)
            t2 = RtlWord.shl(a, sh2) if sh2 else a
            t3 = RtlWord.shl(a, sh3) if sh3 else a
            mid = RtlWord.add(t1, t2) if op1 == "add" else RtlWord.sub(t1, t2)
            target = RtlWord.add(mid, t3) if op2 == "add" else RtlWord.sub(mid, t3)
            yield rewrite(RtlWord.mul(a, RtlWord.const(mult))).to(target)

        # Mux simplifications
        yield rewrite(RtlWord.mux(s, a, a)).to(a)
        yield rewrite(RtlWord.mux(RtlWord.bnot(s), a, b)).to(RtlWord.mux(s, b, a))

    return eg


def _ast_from_term(term_str: str) -> tuple:
    """Safely parse egglog extracted `RtlWord.*(...)` string into a tagged tuple tree."""
    tree = ast.parse(term_str, mode="eval").body

    def _conv(node: ast.AST) -> tuple:
        if not isinstance(node, ast.Call):
            raise ValueError(f"Unexpected AST node: {ast.dump(node)}")
        if isinstance(node.func, ast.Name) and node.func.id == "RtlWord":
            if len(node.args) != 1 or not isinstance(node.args[0], ast.Constant):
                raise ValueError(f"Bad RtlWord var node: {ast.dump(node)}")
            return ("var", str(node.args[0].value))
        if isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Name) and node.func.value.id == "RtlWord":
            op = node.func.attr
            if op == "const":
                val = node.args[0]
                if not isinstance(val, ast.Constant) or not isinstance(val.value, int):
                    raise ValueError(f"Bad const node: {ast.dump(node)}")
                return ("const", int(val.value))
            if op == "shl":
                amt = node.args[1]
                if not isinstance(amt, ast.Constant) or not isinstance(amt.value, int):
                    raise ValueError(f"Bad shl amount: {ast.dump(node)}")
                return ("shl", _conv(node.args[0]), int(amt.value))
            return (op, *(_conv(a) for a in node.args))
        raise ValueError(f"Unexpected call target: {ast.dump(node.func)}")

    return _conv(tree)


def _term_cost(term: tuple) -> int:
    op = term[0]
    base = OP_COSTS.get(op, 10)
    if op in ("var", "const"):
        return base
    if op == "shl":
        return base + _term_cost(term[1])
    return base + sum(_term_cost(arg) for arg in term[1:])


def _term_to_egg(term: tuple) -> "RtlWord":
    op = term[0]
    if op == "var":
        return RtlWord(term[1])
    if op == "const":
        return RtlWord.const(term[1])
    if op == "shl":
        return RtlWord.shl(_term_to_egg(term[1]), term[2])
    if op == "bnot":
        return RtlWord.bnot(_term_to_egg(term[1]))
    if op == "mux":
        return RtlWord.mux(_term_to_egg(term[1]), _term_to_egg(term[2]), _term_to_egg(term[3]))
    return getattr(RtlWord, op)(_term_to_egg(term[1]), _term_to_egg(term[2]))


def _has_real_mux_cond_only(term: tuple, sel_vars: set[str]) -> bool:
    """Guard against matching `mux(bnot(s), ...)` on multi-bit signals when `s` is 1-bit only."""
    op = term[0]
    if op in ("var", "const"):
        return True
    if op == "shl":
        return _has_real_mux_cond_only(term[1], sel_vars)
    if op == "mux":
        sel = term[1]
        if sel[0] not in ("var", "bnot"):
            return False
        if sel[0] == "var" and sel[1] not in sel_vars:
            return False
        if sel[0] == "bnot" and (sel[1][0] != "var" or sel[1][1] not in sel_vars):
            return False
        return _has_real_mux_cond_only(term[2], sel_vars) and _has_real_mux_cond_only(term[3], sel_vars)
    return all(_has_real_mux_cond_only(a, sel_vars) for a in term[1:])


def _param_int(val: Any) -> int:
    if isinstance(val, str):
        return int(val, 2) if set(val) <= {"0", "1"} and val else int(val)
    return int(val)


def _cell_signed_flag(cell: dict[str, Any]) -> bool | None:
    """Return True if signed, False if unsigned, or None if mixed signed/unsigned."""
    ctype = cell["type"]
    if ctype in ("$mux",):
        return False
    params = cell.get("parameters", {})
    a_s = bool(_param_int(params.get("A_SIGNED", 0)))
    if ctype == "$not":
        return a_s
    if ctype == "$shl":
        # Shift amount B is always unsigned for logical left shift.
        return a_s
    b_s = bool(_param_int(params.get("B_SIGNED", 0)))
    if a_s != b_s:
        return None
    return a_s


def _extend_bits(bits: list, width: int, signed: bool) -> list:
    if len(bits) >= width:
        return list(bits[:width])
    pad = bits[-1] if (signed and bits) else "0"
    return list(bits) + [pad] * (width - len(bits))


def _is_eligible_word_cell(cell: dict[str, Any], tainted: set[int]) -> bool:
    ctype = cell["type"]
    if ctype not in ("$add", "$sub", "$mul", "$shl", "$and", "$or", "$xor", "$not", "$mux"):
        return False
    if any(
        isinstance(v, str) and any(ch in v.lower() for ch in ("x", "z"))
        for v in cell.get("parameters", {}).values()
    ):
        return False
    if _cell_signed_flag(cell) is None:
        return False
    conns = cell["connections"]
    y = conns.get("Y", [])
    w = len(y)
    if w < 1:
        return False
    for bits in conns.values():
        if any(b in ("x", "z") or (isinstance(b, int) and b in tainted) for b in bits):
            return False
    if ctype == "$not":
        return 1 <= len(conns.get("A", [])) <= w
    if ctype == "$shl":
        return 1 <= len(conns.get("A", [])) <= w and _const_bits_to_int(conns.get("B", [])) is not None
    if ctype == "$mux":
        return len(conns.get("S", [])) == 1 and len(conns.get("A", [])) == w and len(conns.get("B", [])) == w
    # Allow widening/same-width operands (<= w); they are zero- or sign-extended to w when lifted.
    a_len = len(conns.get("A", []))
    b_len = len(conns.get("B", []))
    return 1 <= a_len <= w and 1 <= b_len <= w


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


def apply_egglog_eqsat(doc: dict[str, Any], top: str, *, iterations: int = 5) -> bool:
    """Run width-preserving, 4-state-taint-safe `egglog` equality saturation on RTLIL JSON."""
    if not _EGGLOG_AVAILABLE:
        raise ValueError("egglog is not installed")

    mod = doc["modules"][top]
    tainted = _tainted_bits(mod)
    cells = mod["cells"]

    # Map output bus tuples -> (cell_name, cell, width) for eligible untainted cells.
    drivers: dict[tuple, tuple[str, dict[str, Any], int]] = {}
    out_use_count: dict[tuple, int] = {}
    for cname, cell in cells.items():
        if _is_eligible_word_cell(cell, tainted):
            yk = tuple(cell["connections"]["Y"])
            drivers[yk] = (cname, cell, len(yk))
    for cell in cells.values():
        dirs = cell.get("port_directions", {})
        for pname, bits in cell["connections"].items():
            if dirs.get(pname) == "input":
                tk = tuple(bits)
                if tk in drivers:
                    out_use_count[tk] = out_use_count.get(tk, 0) + 1

    # Also apply exact zero-equality simplification: (a - b) == 0 -> a == b (for untainted same-width sub)
    changed = False
    for cname, cell in list(cells.items()):
        ctype = cell["type"]
        if ctype not in ("$eq", "$ne"):
            continue
        conns = cell["connections"]
        a_bits, b_bits = conns.get("A", []), conns.get("B", [])
        if any(b in ("x", "z") or (isinstance(b, int) and b in tainted) for b in a_bits + b_bits):
            continue
        if _const_bits_to_int(b_bits) == 0:
            target = tuple(a_bits)
        elif _const_bits_to_int(a_bits) == 0:
            target = tuple(b_bits)
        else:
            continue
        drv = drivers.get(target)
        if drv and drv[1]["type"] == "$sub":
            sub_cell = drv[1]
            if _cell_signed_flag(sub_cell) != _cell_signed_flag(cell):
                continue
            sa, sb = sub_cell["connections"]["A"], sub_cell["connections"]["B"]
            w = len(sa)
            if len(sb) == w and w == len(target):
                cell["connections"]["A"] = list(sa)
                cell["connections"]["B"] = list(sb)
                cell["parameters"]["A_WIDTH"] = w
                cell["parameters"]["B_WIDTH"] = w
                changed = True

    bit_alloc = count(_max_bit_id(mod) + 1)
    cell_alloc = count(len(cells) + 1)

    def _emit_term(term: tuple, width: int, var_map: dict[str, list], target_y: list | None = None) -> list:
        op = term[0]
        if op == "var":
            bits = var_map[term[1]]
            if target_y is not None and bits != target_y:
                cname = f"$egg_{next(cell_alloc)}"
                cells[cname] = {
                    "hide_name": 1,
                    "type": "$pos",
                    "parameters": {"A_SIGNED": 0, "A_WIDTH": width, "Y_WIDTH": width},
                    "attributes": {},
                    "port_directions": {"A": "input", "Y": "output"},
                    "connections": {"A": list(bits), "Y": list(target_y)},
                }
                return target_y
            return bits
        if op == "const":
            bits = _int_to_const_bits(term[1], width)
            if target_y is not None:
                cname = f"$egg_{next(cell_alloc)}"
                cells[cname] = {
                    "hide_name": 1,
                    "type": "$pos",
                    "parameters": {"A_SIGNED": 0, "A_WIDTH": width, "Y_WIDTH": width},
                    "attributes": {},
                    "port_directions": {"A": "input", "Y": "output"},
                    "connections": {"A": bits, "Y": list(target_y)},
                }
                return target_y
            return bits

        y_bits = list(target_y) if target_y is not None else [next(bit_alloc) for _ in range(width)]
        cname = f"$egg_{next(cell_alloc)}"
        if op == "bnot":
            a_bits = _emit_term(term[1], width, var_map)
            cells[cname] = {
                "hide_name": 1,
                "type": "$not",
                "parameters": {"A_SIGNED": 0, "A_WIDTH": width, "Y_WIDTH": width},
                "attributes": {},
                "port_directions": {"A": "input", "Y": "output"},
                "connections": {"A": list(a_bits), "Y": y_bits},
            }
            return y_bits
        if op == "shl":
            a_bits = _emit_term(term[1], width, var_map)
            amt = max(0, int(term[2]))
            bw = max(1, amt.bit_length())
            cells[cname] = {
                "hide_name": 1,
                "type": "$shl",
                "parameters": {"A_SIGNED": 0, "B_SIGNED": 0, "A_WIDTH": width, "B_WIDTH": bw, "Y_WIDTH": width},
                "attributes": {},
                "port_directions": {"A": "input", "B": "input", "Y": "output"},
                "connections": {"A": list(a_bits), "B": _int_to_const_bits(amt, bw), "Y": y_bits},
            }
            return y_bits
        if op == "mux":
            sel_term = term[1]
            if sel_term[0] == "bnot":
                s_base = _emit_term(sel_term[1], 1, var_map)
                s_bits = [next(bit_alloc)]
                cells[f"$egg_{next(cell_alloc)}"] = {
                    "hide_name": 1,
                    "type": "$not",
                    "parameters": {"A_SIGNED": 0, "A_WIDTH": 1, "Y_WIDTH": 1},
                    "attributes": {},
                    "port_directions": {"A": "input", "Y": "output"},
                    "connections": {"A": list(s_base), "Y": s_bits},
                }
            else:
                s_bits = _emit_term(sel_term, 1, var_map)
            a_bits = _emit_term(term[2], width, var_map)
            b_bits = _emit_term(term[3], width, var_map)
            cells[cname] = {
                "hide_name": 1,
                "type": "$mux",
                "parameters": {"WIDTH": width},
                "attributes": {},
                "port_directions": {"A": "input", "B": "input", "S": "input", "Y": "output"},
                "connections": {"S": list(s_bits), "A": list(a_bits), "B": list(b_bits), "Y": y_bits},
            }
            return y_bits

        ctype_map = {"add": "$add", "sub": "$sub", "mul": "$mul", "band": "$and", "bor": "$or", "bxor": "$xor"}
        a_bits = _emit_term(term[1], width, var_map)
        b_bits = _emit_term(term[2], width, var_map)
        cells[cname] = {
            "hide_name": 1,
            "type": ctype_map[op],
            "parameters": {"A_SIGNED": 0, "B_SIGNED": 0, "A_WIDTH": width, "B_WIDTH": width, "Y_WIDTH": width},
            "attributes": {},
            "port_directions": {"A": "input", "B": "input", "Y": "output"},
            "connections": {"A": list(a_bits), "B": list(b_bits), "Y": y_bits},
        }
        return y_bits

    # Extract cones rooted at eligible cells that are either multi-op or const-mul.
    for root_key, (root_name, root_cell, width) in list(drivers.items()):
        if root_name not in cells:
            continue
        var_to_bits: dict[str, list] = {}
        bits_to_var: dict[tuple, str] = {}
        sel_vars: set[str] = set()
        nodes_seen = [0]

        def _get_var(bits: list, is_sel: bool = False) -> str:
            tk = tuple(bits)
            if tk not in bits_to_var:
                vn = f"v{len(bits_to_var)}"
                bits_to_var[tk] = vn
                var_to_bits[vn] = list(bits)
            vn = bits_to_var[tk]
            if is_sel:
                sel_vars.add(vn)
            return vn

        def _lift(bits: list, depth: int, allow_expand: bool = True, is_sel: bool = False, parent_signed: bool = False) -> tuple:
            ext = bits if is_sel else _extend_bits(bits, width, parent_signed)
            cv = _const_bits_to_int(ext)
            if cv is not None and not is_sel:
                # Only lift constants that fit cleanly in signed i64 for egglog.
                if 0 <= cv < (1 << 62):
                    return ("const", cv)
                return ("var", _get_var(ext, is_sel=is_sel))
            tk = tuple(bits)
            if not allow_expand or depth >= _MAX_DEPTH or nodes_seen[0] >= _MAX_NODES_PER_CONE:
                return ("var", _get_var(ext, is_sel=is_sel))
            drv = drivers.get(tk)
            if drv is None or drv[2] != width or is_sel:
                return ("var", _get_var(ext, is_sel=is_sel))
            _, c, _ = drv
            if depth > 0 and out_use_count.get(tk, 0) > 1:
                # Keep shared intermediate wires as variables to avoid duplicating hardware.
                return ("var", _get_var(ext, is_sel=is_sel))
            nodes_seen[0] += 1
            ct = c["type"]
            cn = c["connections"]
            c_signed = bool(_cell_signed_flag(c))
            if ct == "$not":
                return ("bnot", _lift(cn["A"], depth + 1, parent_signed=c_signed))
            if ct == "$shl":
                amt = _const_bits_to_int(cn["B"])
                if amt is None or amt < 0 or amt >= width:
                    return ("var", _get_var(ext, is_sel=is_sel))
                return ("shl", _lift(cn["A"], depth + 1, parent_signed=c_signed), amt)
            if ct == "$mux":
                s_bits = cn["S"]
                s_drv = drivers.get(tuple(s_bits))
                if s_drv and s_drv[1]["type"] == "$not" and s_drv[2] == 1:
                    s_term = ("bnot", ("var", _get_var(s_drv[1]["connections"]["A"], is_sel=True)))
                else:
                    s_term = ("var", _get_var(s_bits, is_sel=True))
                return ("mux", s_term, _lift(cn["A"], depth + 1), _lift(cn["B"], depth + 1))
            op_map = {"$add": "add", "$sub": "sub", "$mul": "mul", "$and": "band", "$or": "bor", "$xor": "bxor"}
            return (
                op_map[ct],
                _lift(cn["A"], depth + 1, parent_signed=c_signed),
                _lift(cn["B"], depth + 1, parent_signed=c_signed),
            )

        orig_term = _lift(list(root_key), 0, parent_signed=bool(_cell_signed_flag(root_cell)))
        if orig_term[0] in ("var", "const"):
            continue
        orig_cost = _term_cost(orig_term)
        # Skip trivial single-gate ops that have no algebraic rewrite opportunity.
        if nodes_seen[0] <= 1 and orig_term[0] not in ("mul", "sub", "mux"):
            continue

        try:
            eg = _build_egraph()
            expr = eg.let("root", _term_to_egg(orig_term))
            eg.run(iterations)
            ext_expr, _ = eg.extract(expr, include_cost=True)
            ext_term = _ast_from_term(str(ext_expr))
        except Exception:
            continue

        if ext_term == orig_term:
            continue
        if not _has_real_mux_cond_only(ext_term, sel_vars):
            continue
        new_cost = _term_cost(ext_term)
        if new_cost >= orig_cost:
            continue

        # Commit strictly lower-cost equivalent expression in place of root cell.
        y_bits = list(root_cell["connections"]["Y"])
        del cells[root_name]
        drivers.pop(root_key, None)
        _emit_term(ext_term, width, var_to_bits, target_y=y_bits)
        changed = True

    return changed
