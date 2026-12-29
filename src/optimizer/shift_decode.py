"""Share control decoding across the outputs of a zero-filling logical right shifter.

The recognizer works on the original elaborated RTLIL graph. Any generated
candidate still goes through the normal interface, equivalence, simulation,
and PPA checks in the workflow.
"""

import re

from src.utils.verilog_helper import interface, uncomment


def shift_ports(source, top):
    spec = interface(source, top)
    if (
        spec.parameters
        or len(spec.ports) != 3
        or re.search(
            r"`(?!timescale\b)|\bcase[xz]\b|'(?:[sS]?[bBoOhHdD][0-9a-fA-F_?]*)?[xXzZ?]",
            uncomment(source),
        )
    ):
        raise ValueError("Expected a fixed-width shifter without explicit don't-cares")
    ins, outs = [], []
    for name, (direction, shape, dims) in spec.ports.items():
        match = re.fullmatch(r"\[(\d+):0\]", shape)
        if not match or dims or direction not in ("input", "output"):
            raise ValueError("Expected unsigned descending buses")
        (ins if direction == "input" else outs).append((int(match[1]) + 1, name))
    if len(ins) != 2:
        raise ValueError("Expected data and shift amount inputs")
    (k, ctrl), (width, data) = sorted(ins)
    if not (3 <= k <= 6 and width == 1 << k and outs[0][0] == width):
        raise ValueError("Expected equal input and output widths with a binary shift amount")
    return spec, data, ctrl, outs[0][1], k


def _recognize(module, data, ctrl, dst, k):
    ports = module["ports"]
    word, amount, result = (ports[name]["bits"] for name in (data, ctrl, dst))
    width = 1 << k
    if (len(word), len(amount), len(result)) != (width, k, width):
        raise ValueError("Port widths changed at elaboration")
    cells = list(module["cells"].values())
    if len(cells) == 1 and cells[0]["type"] == "$shr":
        c = cells[0]["connections"]
        if c["A"] == word and c["B"] == amount and c["Y"] == result:
            return
    # For each shift amount a mux cone collapses to a fixed input bit or
    # constant. Compare its entire permutation (including all padding bits).
    drivers = {}
    controls = {bit: i for i, bit in enumerate(amount)}
    for cell in cells:
        c = cell["connections"]
        if cell["type"] != "$mux" or len(c["S"]) != 1 or c["S"][0] not in controls:
            raise ValueError("Expected muxes directly controlled by shift bits")
        for y, a, b in zip(c["Y"], c["A"], c["B"], strict=True):
            if y in drivers or y in controls or y in word or not isinstance(y, int):
                raise ValueError("Conflicting mux drivers")
            drivers[y] = (a, b, controls[c["S"][0]])
    for shift in range(width):
        for i, bit in enumerate(result):
            seen = set()
            while bit in drivers:
                if bit in seen:
                    raise ValueError("Mux cycle")
                seen.add(bit)
                a, b, j = drivers[bit]
                bit = b if shift & (1 << j) else a
            if bit != (word[i + shift] if i + shift < width else "0"):
                raise ValueError("Mux graph is not a zero-filled logical right shift")


def _wide(lines, wire, prefix, data, ctrl, dst, k):
    """Fuse two non-adjacent stages; let the mapper build the residual shift."""
    width = 1 << k
    # Moving the most significant shift into the decode removes half of its
    # possible data inputs. Pair it with a smaller displacement.
    a, b = (k - 3 if k < 6 else 0), k - 1
    mask = (width - 1) ^ (1 << a) ^ (1 << b)
    v = prefix + "pre"
    lines.append(f"    wire [{width-1}:0] {v} = {data} >> ({ctrl} & {k}'d{mask});")
    selects = []
    for j in range(4):
        x = ("" if j & 1 else "~") + f"{ctrl}[{a}]"
        y = ("" if j & 2 else "~") + f"{ctrl}[{b}]"
        selects.append(wire(f"d{j}", f"{x} & {y}", keep=True))
    for i in range(width):
        terms = []
        for j, select in enumerate(selects):
            pos = i + (j & 1) * (1 << a) + (j >> 1) * (1 << b)
            if pos < width:
                terms.append(f"({select} & {v}[{pos}])")
        expr = " | ".join(terms)
        if k == 4 and len(terms) == 2:
            expr = f"~{ctrl}[{b}] & ({ctrl}[{a}] ? {v}[{i+(1<<a)}] : {v}[{i}])"
        lines.append(f"    assign {dst}[{i}] = {expr};")


def _single_lane(lines, wire, data, ctrl, dst):
    """Decode the low bits once and share each upper result with its lower neighbour."""
    a, b, msb = (f"{ctrl}[{i}]" for i in range(3))
    s = wire("upper", msb)
    d, inv = {}, {}
    for j in (0, 3, 1, 2):
        x = "~" + a if j & 1 else a
        y = "~" + b if j & 2 else b
        d[j] = wire(f"d{j}", f"~({x} | {y})")
        inv[j] = wire(f"n{j}", f"~{d[j]}")

    def bit(i):
        return f"{data}[{i}]"

    def term(i, j):
        return f"({bit(i+j)} & {d[j]})"

    lo, hi = [], []
    for i in range(4):
        lo.append(wire(f"l0_{i}", f"~({term(i,2)} | {term(i,1)})"))
        hi.append(wire(f"h0_{i}", f"~({s} | {term(i,3)} | {term(i,0)})", keep=True))

    # Rows 0 and 1 both choose between odd positions 5 and 7 via b.
    # Their remaining columns select even positions or force zero.
    pair = wire("pair0", f"({b} & {bit(7)}) | (~{b} & {bit(5)})")
    for i in range(4):
        if i < 2:
            terms = [inv[j] for j in range(4 - i, 4)]
            disable = a if i else "~" + a
            terms.append(f"({disable} | {pair})")
            terms.extend(f"({inv[j]} | {bit(i+4+j)})" for j in range(i, 4 - i, 2))
            upper = " & ".join(terms)
        else:
            upper = " | ".join(f"({d[j]} & {bit(i+4+j)})" for j in range(4 - i))
        z = wire(f"z0_{i}", f"~({upper})")
        # Reuse the high half as the low result when the MSB is set.
        lines.append(f"    assign {dst}[{i+4}] = ~({s} | {z});")
        lines.append(f"    assign {dst}[{i}] = ~(({lo[i]} & {hi[i]}) | ({s} & {z}));")


def shared_shift_decode(module, spec, data, ctrl, dst, k):
    _recognize(module, data, ctrl, dst, k)
    prefix = "_sd_"
    while any(p.startswith(prefix) for p in spec.ports):
        prefix += "_"
    lines = [spec.header]
    if spec.declarations:
        lines.append(spec.declarations)

    def wire(name, expr, keep=False):
        name = prefix + name
        attr = "(* keep *) " if keep else ""
        lines.append(f"    {attr}wire {name} = {expr};")
        return name

    if k == 3:
        _single_lane(lines, wire, data, ctrl, dst)
    else:
        _wide(lines, wire, prefix, data, ctrl, dst, k)
    return "\n".join([*lines, "endmodule", ""])
