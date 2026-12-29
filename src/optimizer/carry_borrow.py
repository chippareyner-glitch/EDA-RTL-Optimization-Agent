"""Recognize conditional unsigned magnitude paths by enumerating control cofactors.

Treat every bit of the add and subtract operations as a distinct symbol. Only
the two sign bits, comparison, and zero flag may decide which symbols are routed.
Supports both carry/borrow-propagation sharing (`carry_borrow`) with tunable
carry-skip / comparator-polarity parameters and parallel widened subtraction
(`parallel_borrow`) so an agent or LLM can pick the best trade-off for the active
technology mapper and bit width. Every generated candidate still passes regular
independent formal and simulation equivalence verification.
"""

from itertools import product
from pathlib import Path
import re

from src.utils.verilog_helper import interface, uncomment


def _require(condition, msg="Unsupported conditional magnitude path"):
    if not condition:
        raise ValueError(msg)


def ports_for_arithmetic(source, top):
    spec = interface(source, top)
    _require(
        len(spec.ports) == 3
        and not re.search(r"\b(?:always_ff|posedge|negedge|casex|casez)\b|'[xzXZ]", uncomment(source))
    )
    _require(
        all(
            direction in ("input", "output") and re.fullmatch(r"\[[^:]+:0\]", shape) and not dims
            for direction, shape, dims in spec.ports.values()
        )
    )
    _require(all(re.fullmatch(r"\d+", v) for _, v in spec.parameters.values()))
    return spec


def _routing(module):
    from src.optimizer.rtlil_arith import _is_unsigned

    ports = module["ports"]
    ins = [name for name, port in ports.items() if port["direction"] == "input"]
    outs = [name for name, port in ports.items() if port["direction"] == "output"]
    _require(len(ins) == 2 and len(outs) == 1 and len(ports) == 3)
    cells = list(module["cells"].values())
    subs = [cell["connections"] for cell in cells if cell["type"] == "$sub"]
    _require(len(subs) == 1)
    if ports[ins[0]]["bits"][:-1] != subs[0]["A"]:
        ins.reverse()
    a, b, y = [ports[name]["bits"] for name in (*ins, *outs)]
    w = len(a) - 1
    _require(4 <= w <= 64 and len(b) == len(y) == len(a))
    _require(
        all(not p.get("signed") and not p.get("offset") and not p.get("upto") for p in ports.values())
    )
    left, right = a[:-1], b[:-1]
    drivers = {}
    sums = []
    for cell in cells:
        kind = cell["type"]
        c = cell["connections"]
        _require("Y" in c and _is_unsigned(cell))
        for index, bit in enumerate(c["Y"]):
            _require(isinstance(bit, int) and bit not in drivers and bit not in a + b)
            drivers[bit] = (kind, c, index)
        if kind in ("$add", "$sub"):
            _require(len(c["Y"]) == w)
            _require(
                (c["A"] == left and c["B"] == right)
                or (kind == "$add" and c["A"] == right and c["B"] == left)
            )
            if kind == "$add":
                sums.append(c["Y"])
    _require(sums and len(cells) <= 512)

    def evaluate(sa, sb, greater, zero):
        known = {a[-1]: sa, b[-1]: sb, "0": 0, "1": 1}
        visiting = set()

        def flag(bits):
            _require(len(bits) == 1)
            v = read(bits[0])
            _require(v in (0, 1))
            return v

        def read(bit):
            if bit in known:
                return known[bit]
            _require(bit in drivers and bit not in visiting and len(visiting) < 128)
            visiting.add(bit)
            op, c, i = drivers[bit]
            if op in ("$add", "$sub"):
                val = (op, i)
            elif op == "$mux":
                val = read(c["B" if flag(c["S"]) else "A"][i])
            elif op in ("$gt", "$lt"):
                x, z = (c["A"], c["B"]) if op == "$gt" else (c["B"], c["A"])
                _require(x == left and z == right)
                val = greater
            elif op in ("$logic_not", "$reduce_bool", "$reduce_or") and c["A"] in sums:
                val = zero if op == "$logic_not" else 1 - zero
            elif op in ("$logic_not", "$not"):
                val = 1 - flag(c["A"])
            else:
                _require("B" in c and len(c["Y"]) == 1)
                x, z = flag(c["A"]), flag(c["B"])
                if op in ("$xor", "$ne"):
                    val = x ^ z
                elif op in ("$eq", "$xnor"):
                    val = 1 ^ (x ^ z)
                elif op in ("$and", "$logic_and"):
                    val = x & z
                elif op in ("$or", "$logic_or"):
                    val = x | z
                else:
                    raise ValueError("Unsupported arithmetic control")
            visiting.remove(bit)
            known[bit] = val
            return val

        expected = "$sub" if sa == sb else "$add"
        _require(all(read(bit) == (expected, i) for i, bit in enumerate(y[:-1])))
        return flag(y[-1:])

    # Abstract flags vary independently. Reject any reachable unknown or
    # dependence of the subtract path on the sum-zero flag.
    sign_modes = {False, True}
    for sa, sb, gt, zero in product(range(2), repeat=4):
        result = evaluate(sa, sb, gt, zero)
        sign = sa if gt else sb
        sign_modes = {
            suppress
            for suppress in sign_modes
            if result == (0 if suppress and zero and sa != sb else sign)
        }
        _require(sign_modes)
    return ins[0], ins[1], outs[0], w, sign_modes.pop()


def _validate_options(group, first, high, polarity):
    group = int(group)
    first = int(first)
    high = int(high)
    polarity = int(polarity)
    _require(2 <= group <= 12, "group must be in [2, 12]")
    _require(1 <= first <= 12, "first must be in [1, 12]")
    _require(2 <= high <= 32, "high must be in [2, 32]")
    _require(0 <= polarity <= 15, "polarity must be a 4-bit mask in [0, 15]")
    return group, first, high, polarity


def _body(
    a,
    b,
    out,
    width,
    suppress,
    group=5,
    first=4,
    high=16,
    polarity=5,
    use_x=False,
    keep_pass=True,
    start_at_first=False,
    mux_sign=False,
    polarity_mask=None,
    use_x_mask=0,
):
    """A group bypasses its local recurrence iff every bit propagates."""
    group, first, high, polarity = _validate_options(group, first, high, polarity)
    # Two nearly even comparison chains, capped at `high` high bits. Optional
    # per-bit polarity/differ masks and MUX+keep sign output let the caller
    # balance load and area for the active mapper.
    eff_high = min(high, (width + 1) // 2)
    cut = width - eff_high
    keep_attr = "(* keep *) " if keep_pass else ""
    pmask = None if polarity_mask is None else int(polarity_mask)
    xmask = int(use_x_mask)
    lines = [
        f"wire [{width-1}:0] cb_a = {a}[{width-1}:0], cb_b = {b}[{width-1}:0];",
        f"wire cb_same = {a}[{width}] ~^ {b}[{width}];",
        f"wire [{width-1}:0] cb_x = cb_a ^ cb_b;",
        f"wire [{width-1}:0] cb_p = cb_x ^ {{{width}{{cb_same}}}};",
        f"wire [{width-1}:0] cb_k;",
        "assign cb_k[0] = 0;",
    ]
    for i in range(1, width):
        j = i - 1
        value = f"cb_p[{j}] ? cb_k[{j}] : cb_b[{j}]"
        do_skip = (
            (j >= first and (i - first) % group == 0 and i >= group)
            if start_at_first
            else (i > first and (i - first) % group == 0)
        )
        if do_skip:
            low = i - group
            chain = f"cb_b[{low}]"
            for pos in range(low + 1, i):
                chain = f"cb_p[{pos}] ? ({chain}) : cb_b[{pos}]"
            lines.append(f"{keep_attr}wire cb_pass{i} = &cb_p[{j}:{low}];")
            value = f"cb_pass{i} ? cb_k[{low}] : ({chain})"
        lines.append(f"assign cb_k[{i}] = {value};")
    lines.extend(
        [
            f"wire [{width-1}:0] cb_mag = cb_x ^ cb_k;",
            f"wire [{width}:0] cb_gt;",
            "assign cb_gt[0] = 0;",
        ]
    )
    for i in range(width):
        use_a = ((pmask >> i) & 1) if pmask is not None else ((polarity >> (i % 4)) & 1)
        bit = f"cb_a[{i}]" if use_a else f"~cb_b[{i}]"
        p = "cb_x" if (use_x or ((xmask >> i) & 1)) else "cb_p"
        expr = bit if i == cut else f"{p}[{i}] ? {bit} : cb_gt[{i}]"
        lines.append(f"assign cb_gt[{i+1}] = {expr};")
    hi_p = "cb_x" if use_x else "cb_p"
    if mux_sign:
        sign_decl = f"(* keep *) wire cb_sign = cb_greater ? {a}[{width}] : {b}[{width}];"
    else:
        sign_decl = f"wire cb_sign = (cb_greater & {a}[{width}]) | (~cb_greater & {b}[{width}]);"
    lines.extend(
        [
            f"wire cb_greater = (|{hi_p}[{width-1}:{cut}]) ? cb_gt[{width}] : cb_gt[{cut}];",
            sign_decl,
        ]
    )
    sign = "cb_sign & (cb_same | (|cb_mag))" if suppress else "cb_sign"
    lines.append(f"assign {out} = {{{sign}, cb_mag}};")
    return "\n".join("    " + line for line in lines)


def _parallel(a, b, out, width, suppress):
    """Use a widened subtraction for the difference and strict comparison.

    Bit width is one larger than the magnitude, so the MSB is its borrow.
    A clear borrow includes ties, which must go to the second operand.
    """
    sign = "cb_sign & (cb_same | cb_nonzero)" if suppress else "cb_sign"
    return f"""    wire [{width-1}:0] cb_a = {a}[{width-1}:0], cb_b = {b}[{width-1}:0];
    wire cb_same = {a}[{width}] ~^ {b}[{width}];
    wire [{width-1}:0] cb_x = cb_a ^ cb_b;
    wire [{width}:0] cb_diff = {{1'b0, cb_a}} - {{1'b0, cb_b}};
    wire [{width-1}:0] cb_add = cb_a + cb_b;
    wire [{width-1}:0] cb_mag = cb_same ? cb_diff[{width-1}:0] : cb_add;
    wire cb_greater = ~cb_diff[{width}] & (|cb_x);
    wire cb_nonzero = |cb_add;
    wire cb_sign = (cb_greater & {a}[{width}]) | (~cb_greater & {b}[{width}]);
    assign {out} = {{{sign}, cb_mag}};"""


def candidate(module, spec, source, top, *, parallel=False, **options):
    from src.optimizer.rtlil_arith import _emit_inline_generate_netlist

    _require(not any(n.startswith("cb_") for n in (*spec.parameters, *spec.ports)))
    inputs = _routing(module)
    body = _parallel(*inputs) if parallel else _body(*inputs, **options)
    if not spec.parameters:
        return f"{spec.header}\n{spec.declarations}\n{body}\nendmodule\n"
    internal = f"{top}__mapped"
    emitted = _emit_inline_generate_netlist(
        source, spec, top, internal, f"module {internal}();\n{body}\nendmodule\n"
    )
    _require(emitted is not None)
    return emitted


def generate_carry_borrow_candidate(
    original_source,
    top,
    work_dir,
    *,
    parallel=False,
    group=5,
    first=4,
    high=16,
    polarity=5,
    use_x=False,
    keep_pass=True,
    start_at_first=False,
    mux_sign=False,
    polarity_mask=None,
    use_x_mask=0,
    post_recipe="none",
    elaboration_cache=None,
):
    """Build a verified-structure conditional magnitude candidate with optional X-safe ABC post-pass."""
    from src.optimizer.rtlil_arith import (
        _EXPLICIT_XZ_RE,
        _KEEP_UNDEFINED,
        XSAFE_RECIPES,
        _elaborate,
        generate_rtlil_candidate,
    )

    work = Path(work_dir)
    work.mkdir(parents=True, exist_ok=True)
    spec = ports_for_arithmetic(original_source, top)
    _require(not _EXPLICIT_XZ_RE.search(uncomment(original_source)), "Explicit unknowns in arithmetic input")
    elab_dir = work / "elab"
    elab_dir.mkdir(parents=True, exist_ok=True)
    (elab_dir / "input.v").write_text(original_source, encoding="utf-8")
    doc = _elaborate(original_source, top, _KEEP_UNDEFINED, elab_dir, elaboration_cache)
    code = candidate(
        doc["modules"][top],
        spec,
        original_source,
        top,
        parallel=bool(parallel),
        group=group,
        first=first,
        high=high,
        polarity=polarity,
        use_x=bool(use_x),
        keep_pass=bool(keep_pass),
        start_at_first=bool(start_at_first),
        mux_sign=bool(mux_sign),
        polarity_mask=polarity_mask,
        use_x_mask=use_x_mask,
    )
    if post_recipe and post_recipe != "none":
        _require(post_recipe in XSAFE_RECIPES, f"Unknown post_recipe '{post_recipe}'")
        code = generate_rtlil_candidate(
            code, original_source, top, post_recipe, work / "post", elaboration_cache=None
        )
    return code
