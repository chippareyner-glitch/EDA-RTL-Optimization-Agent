"""Recognize conditional unsigned magnitude paths by enumerating control cofactors.

Treat every bit of the add and subtract operations as a distinct symbol. Only
the two sign bits, comparison and zero flag may decide which symbols are routed.
The generated candidate still has to pass the regular independent proof.
"""

from itertools import product
import re
from src.utils.verilog_helper import interface, uncomment


def _require(condition):
    if not condition:
        raise ValueError("Unsupported conditional magnitude path")


def ports_for_arithmetic(source, top):
    spec = interface(source, top)
    _require(
        len(spec.ports) == 3
        and not re.search(
            r"`(?!timescale\b)|\b(?:always_ff|posedge|negedge|casex|casez)\b|'(?:[sS]?[bBoOhHdD][0-9a-fA-F_]*)?[xXzZ?]",
            uncomment(source),
        )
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
    _require(len(cells) <= 512)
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
    _require(sums)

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
                _require(len(c["Y"]) == 1)
                x, z = (c["A"], c["B"]) if op == "$gt" else (c["B"], c["A"])
                _require(x == left and z == right)
                val = greater
            elif op in ("$logic_not", "$reduce_bool", "$reduce_or") and c["A"] in sums:
                _require(len(c["Y"]) == 1)
                val = zero if op == "$logic_not" else 1 - zero
            elif op in ("$logic_not", "$not"):
                _require(len(c["Y"]) == 1)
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


def _body(a, b, out, width, suppress, group=5, first=4, high=16, polarity=5, use_x=False):
    """A group bypasses its local recurrence iff every bit propagates."""
    # Two nearly even comparison chains, capped at 16 high bits. A regular
    # alternating phase shares the load between equivalent A and ~B lines.
    high = min(high, (width + 1) // 2)
    cut = width - high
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
        if i > first and (i - first) % group == 0:
            low = i - group
            chain = f"cb_b[{low}]"
            for pos in range(low + 1, i):
                chain = f"cb_p[{pos}] ? ({chain}) : cb_b[{pos}]"
            lines.append(f"(* keep *) wire cb_pass{i} = &cb_p[{j}:{low}];")
            value = f"cb_pass{i} ? cb_k[{low}] : ({chain})"
        lines.append(f"assign cb_k[{i}] = {value};")
    lines.extend(
        [
            f"wire [{width-1}:0] cb_mag = cb_x ^ cb_k;",
            f"wire [{width}:0] cb_gt;",
            "assign cb_gt[0] = 0;",
        ]
    )
    p = "cb_x" if use_x else "cb_p"
    for i in range(width):
        bit = f"cb_a[{i}]" if polarity >> (i % 4) & 1 else f"~cb_b[{i}]"
        expr = bit if i == cut else f"{p}[{i}] ? {bit} : cb_gt[{i}]"
        lines.append(f"assign cb_gt[{i+1}] = {expr};")
    lines.extend(
        [
            f"wire cb_greater = (|{p}[{width-1}:{cut}]) ? cb_gt[{width}] : cb_gt[{cut}];",
            f"wire cb_sign = (cb_greater & {a}[{width}]) | (~cb_greater & {b}[{width}]);",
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
