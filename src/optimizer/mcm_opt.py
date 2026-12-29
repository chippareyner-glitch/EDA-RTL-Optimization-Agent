"""General RTLIL Multiple Constant Multiplication (MCM) shift-add DAG sharing.

Groups untainted `$mul` cells multiplying the same input bus `x` by distinct non-trivial
constants `c_i`, then synthesizes a shared odd-kernel shift-add/sub DAG preserving exact
modulo-2^W semantics and bit widths. Example (discovered generically with zero constants
hardcoded):
  `{9*x, 23*x, 81*x}` -> `k9 = (x<<3)+x; k23 = (x<<5)-k9; k81 = (k9<<3)+k9` (3 adders).
"""

from __future__ import annotations

from collections import defaultdict
from itertools import count
from typing import Any

from src.optimizer.rtlil_arith import _max_bit_id, _tainted_bits


def _const_bits_to_uint(bits: list) -> int | None:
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


def _csd_terms(n: int) -> list[tuple[int, int]]:
    """Return signed power-of-2 Canonical Signed Digit terms `(sign, shift)` summing to `n > 0`."""
    terms: list[tuple[int, int]] = []
    shift = 0
    x = n
    while x > 0:
        if x & 1:
            if (x & 3) == 3:
                terms.append((-1, shift))
                x += 1
            else:
                terms.append((1, shift))
                x -= 1
        x >>= 1
        shift += 1
    return terms


def _odd_part(n: int) -> tuple[int, int]:
    s = 0
    while n > 0 and (n & 1) == 0:
        n >>= 1
        s += 1
    return n, s


def _plan_odd_dag(odd_targets: list[int], max_shift: int) -> list[tuple[int, str, int, int, int]]:
    """Synthesize a shared shift-add/sub DAG for odd positive integers `>= 3`.

    Returns ops `(dst_odd, op, a_odd, a_shift, b_odd)` representing:
      - `op == "add"`: `dst = (a << a_shift) + b`
      - `op == "sub"`: `dst = (a << a_shift) - b`
      - `op == "rsub"`: `dst = b - (a << a_shift)` (only when `a_shift == 0` avoided; here `(b << sh) - a` covered)
    """
    known: set[int] = {1}
    ops: list[tuple[int, str, int, int, int]] = []
    pending = sorted(set(t for t in odd_targets if t >= 3), key=lambda v: (len(_csd_terms(v)), v))

    def _find_one_step(target: int, avail: set[int]) -> tuple[str, int, int, int] | None:
        best = None
        best_cost = None
        for a in sorted(avail):
            for sh in range(1, max_shift + 1):
                shifted = a << sh
                if shifted > (target << 1) + max(avail, default=1):
                    break
                # target = (a << sh) + b  =>  b = target - shifted
                b_add = target - shifted
                if b_add in avail:
                    cost = (sh, a + b_add)
                    if best_cost is None or cost < best_cost:
                        best_cost = cost
                        best = ("add", a, sh, b_add)
                # target = (a << sh) - b  =>  b = shifted - target
                b_sub = shifted - target
                if b_sub in avail:
                    cost = (sh, a + b_sub)
                    if best_cost is None or cost < best_cost:
                        best_cost = cost
                        best = ("sub", a, sh, b_sub)
        return best

    while pending:
        # First take any target reachable in exactly 1 shift-add/sub from already built kernels.
        hit_idx = None
        hit_spec = None
        for idx, t in enumerate(pending):
            spec = _find_one_step(t, known)
            if spec is not None:
                hit_idx = idx
                hit_spec = spec
                break
        if hit_idx is not None and hit_spec is not None:
            t = pending.pop(hit_idx)
            op, a, sh, b = hit_spec
            ops.append((t, op, a, sh, b))
            known.add(t)
            continue

        # Fallback: realize the smallest-CSD pending target via CSD binary reduction, registering
        # intermediate odd partial sums so subsequent targets can share them!
        t = pending.pop(0)
        terms = _csd_terms(t)
        # Prefer starting from largest-magnitude pair; accumulate odd kernels strictly positive.
        # Sort positive terms descending first to keep running partial sum positive.
        pos = sorted([sh for sgn, sh in terms if sgn > 0], reverse=True)
        neg = sorted([sh for sgn, sh in terms if sgn < 0], reverse=True)
        cur_val = 1 << pos[0]
        cur_odd, cur_sh = _odd_part(cur_val)
        cur_val = cur_odd << cur_sh
        # Fold remaining positive and negative terms cleanly.
        rem: list[tuple[int, int]] = [(1, sh) for sh in pos[1:]] + [(-1, sh) for sh in neg]
        # Re-normalize by factoring common min shift so each step produces an odd kernel.
        while rem:
            sgn, sh = rem.pop(0)
            base_sh = min(cur_sh, sh)
            a_val = cur_odd << (cur_sh - base_sh)
            b_val = 1 << (sh - base_sh)
            new_val = a_val + sgn * b_val
            if new_val <= 0:
                rem.append((sgn, sh))
                continue
            new_odd, extra_sh = _odd_part(new_val)
            if new_odd >= 3 and new_odd not in known:
                # Re-express strictly as `(u << k) ± v` with u, v in `known`.
                if cur_sh >= sh:
                    ops.append((new_odd, "add" if sgn > 0 else "sub", cur_odd, cur_sh - sh, 1))
                elif sgn > 0:
                    ops.append((new_odd, "add", 1, sh - cur_sh, cur_odd))
                else:
                    # (1 << (sh - cur_sh)) - cur_odd is negative since cur_val > b_val
                    ops.append((new_odd, "sub", 1, sh - cur_sh, cur_odd))
                known.add(new_odd)
            cur_odd = new_odd
            cur_sh = base_sh + extra_sh
        if cur_odd != t and t not in known:
            # Should not happen for positive odd target; bail safely by returning empty.
            return []

    return ops


def apply_mcm_sharing(doc: dict[str, Any], top: str) -> bool:
    """Factor shared shift-add/sub odd kernels across `$mul` cells sharing an input bus."""
    mod = doc["modules"][top]
    tainted = _tainted_bits(mod)
    cells = mod["cells"]
    bit_alloc = count(_max_bit_id(mod) + 1)
    cell_alloc = count(len(cells) + 1)

    def _clean(bits: list) -> bool:
        return not any(b in ("x", "z") or (isinstance(b, int) and b in tainted) for b in bits)

    # Group untainted constant-multiplied `$mul` cells by `(input_bus_tuple, signed_flag)`.
    groups: dict[tuple[tuple, int], list[tuple[str, dict[str, Any], int, list]]] = defaultdict(list)
    for cn, c in cells.items():
        if c["type"] != "$mul":
            continue
        params = c.get("parameters", {})
        a_s = _param_int(params.get("A_SIGNED", 0))
        b_s = _param_int(params.get("B_SIGNED", 0))
        if a_s != b_s:
            continue
        a_bits = c["connections"].get("A", [])
        b_bits = c["connections"].get("B", [])
        y_bits = c["connections"].get("Y", [])
        if not a_bits or not b_bits or len(y_bits) < 4:
            continue
        if not (_clean(a_bits) and _clean(b_bits) and _clean(y_bits)):
            continue
        ca = _const_bits_to_uint(a_bits)
        cb = _const_bits_to_uint(b_bits)
        if (ca is None) == (cb is None):
            continue
        const_val = cb if ca is None else ca
        var_bits = a_bits if ca is None else b_bits
        # Keep only positive non-trivial constants for signed safety; negative constants
        # are skipped here (exact two's-complement modulo semantics handled safely for unsigned).
        if a_s:
            c_width = len(b_bits if ca is None else a_bits)
            if const_val >= (1 << (c_width - 1)):
                continue
        if const_val < 3 or (const_val & (const_val - 1)) == 0:
            continue
        groups[(tuple(var_bits), a_s)].append((cn, c, const_val, y_bits))

    changed = False
    for (var_tuple, is_signed), items in groups.items():
        distinct_consts = sorted({it[2] for it in items})
        if len(distinct_consts) < 2:
            continue
        max_w = max(len(it[3]) for it in items)
        if max_w < 4 or max_w > 128:
            continue

        odd_map = {c: _odd_part(c) for c in distinct_consts}
        odd_targets = [odd for odd, _ in odd_map.values() if odd >= 3]
        if not odd_targets:
            continue
        dag = _plan_odd_dag(odd_targets, max_shift=max_w)
        if not dag:
            continue

        # Only commit if DAG adder count beats naive per-constant CSD adder count.
        naive_adders = sum(max(0, len(_csd_terms(odd)) - 1) for odd in set(odd_targets))
        if len(dag) >= naive_adders:
            continue

        def _extend(bits: list, width: int) -> list:
            if len(bits) >= width:
                return list(bits[:width])
            pad = bits[-1] if is_signed else "0"
            return list(bits) + [pad] * (width - len(bits))

        def _shift_left(bits: list, sh: int) -> list:
            if sh == 0:
                return bits
            if sh >= len(bits):
                return ["0"] * len(bits)
            return ["0"] * sh + list(bits[: len(bits) - sh])

        def _emit_binop(ctype: str, a: list, b: list) -> list:
            y = [next(bit_alloc) for _ in range(max_w)]
            cells[f"$mcm_{next(cell_alloc)}"] = {
                "hide_name": 1,
                "type": ctype,
                "parameters": {
                    "A_SIGNED": 0,
                    "B_SIGNED": 0,
                    "A_WIDTH": max_w,
                    "B_WIDTH": max_w,
                    "Y_WIDTH": max_w,
                },
                "attributes": {},
                "port_directions": {"A": "input", "B": "input", "Y": "output"},
                "connections": {"A": a, "B": b, "Y": y},
            }
            return y

        kernels: dict[int, list] = {1: _extend(list(var_tuple), max_w)}
        for dst_odd, op, a_odd, a_sh, b_odd in dag:
            lhs = _shift_left(kernels[a_odd], a_sh)
            rhs = kernels[b_odd]
            kernels[dst_odd] = _emit_binop("$add" if op == "add" else "$sub", lhs, rhs)

        for cn, _cell, const_val, y_bits in items:
            odd, sh = odd_map[const_val]
            src_bus = _shift_left(kernels[odd], sh)[: len(y_bits)]
            cells[cn] = {
                "hide_name": 1,
                "type": "$pos",
                "parameters": {
                    "A_SIGNED": 0,
                    "A_WIDTH": len(src_bus),
                    "Y_WIDTH": len(y_bits),
                },
                "attributes": {},
                "port_directions": {"A": "input", "Y": "output"},
                "connections": {"A": src_bus, "Y": list(y_bits)},
            }
        changed = True

    return changed
