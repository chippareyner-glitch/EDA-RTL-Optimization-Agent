"""Design-independent zero-API candidates generated from the supplied source."""

from pathlib import Path
import re

from src.utils.verilog_helper import IDENT, interface, uncomment
from src.optimizer.fsm_min import minimize_fsm_states, recode_table
from src.optimizer.structural_rules import factor_sum_pairs, fold_and_precompute, fold_cyclic_banks


def negate_muxes(source, top):
    """A two's-complement negate toggles bit i iff some lower bit is set."""
    clean = uncomment(source)
    spec = interface(source, top)
    known_widths = {}
    for pname, (_, shape, dims) in spec.ports.items():
        m = re.fullmatch(r"\[(\d+):0\]", shape)
        if m and not dims:
            known_widths[pname] = int(m[1]) + 1
    for shape, decl_names in re.findall(
        r"\b(?:wire|reg|logic)\s+(?:signed\s+)?\[(\d+):0\]\s+([^;]+);", clean
    ):
        w_val = int(shape) + 1
        for item in decl_names.split(","):
            nm = item.strip()
            if re.fullmatch(IDENT, nm):
                known_widths[nm] = w_val

    pattern = re.compile(
        rf"(assign\s+{IDENT}\s*=\s*)([^;?]+?)\s*\?\s*~\s*({IDENT})\s*\+\s*1'b1\s*:\s*\3\s*;"
    )

    def rewrite(match):
        assignment, cond, word = match.groups()
        name = assignment.split()[1]
        bound = str(known_widths[word]) if word in known_widths else f"$bits({word})"
        return (
            f"genvar k_{name};\ngenerate\n"
            f"for (k_{name} = 0; k_{name} < {bound}; k_{name} = k_{name} + 1) begin : opt_neg_{name}\n"
            f"    if (k_{name} == 0) assign {name}[0] = {word}[0];\n"
            f"    else assign {name}[k_{name}] = {word}[k_{name}] ^ (({cond.strip()}) & (|{word}[k_{name}-1:0]));\n"
            "end\nendgenerate"
        )

    return pattern.sub(rewrite, clean)


def block_increment(source, top):
    spec = interface(source, top)
    scalar = {n for n, (_, shape, dims) in spec.ports.items() if not shape and not dims}
    clean = uncomment(source)
    scalar.update(re.findall(rf"\b(?:wire|reg|logic)\s+({IDENT})\s*;", clean))
    pattern = re.compile(rf"assign\s+({IDENT})\s*=\s*({IDENT})\s*\+\s*({IDENT})\s*;")

    def rewrite(m):
        dst, word, inc = m.groups()
        if inc not in scalar or word not in spec.ports or not spec.ports[word][1].startswith("["):
            return m.group()
        if dst not in spec.ports or spec.ports[word][1:] != spec.ports[dst][1:]:
            return m.group()
        if not spec.ports[word][1].endswith(":0]"):
            return m.group()
        return (
            f"genvar k_{dst};\ngenerate\n"
            f"for (k_{dst} = 0; k_{dst} < $bits({word}); k_{dst} = k_{dst} + 4) begin : opt_inc_{dst}\n"
            f"    localparam W = ($bits({word}) - k_{dst} < 4) ? $bits({word}) - k_{dst} : 4;\n"
            "    wire carry;\n"
            f"    if (k_{dst} == 0) assign carry = {inc};\n"
            f"    else assign carry = {inc} & (&{word}[k_{dst}-1:0]);\n"
            f"    assign {dst}[k_{dst}+:W] = {word}[k_{dst}+:W] + carry;\n"
            "end\nendgenerate"
        )

    return pattern.sub(rewrite, clean)


def pipeline_partial_sums(source, top):
    """Retiming opportunity: delay one partial sum instead of two unsigned operands,
    and replace the stage ripple carry-add with a fast parallel prefix incrementer.
    """
    code = uncomment(source)
    simple_registers = {}
    block = re.compile(
        r"always\s*@\s*\(([^()]+)\)\s*begin\s*if\s*\((!\s*\w+)\)\s*begin"
        r"((?:\s*\w+\s*<=\s*(?:\d*'d0|0)\s*;)*)\s*end\s*else\s*begin"
        r"((?:\s*\w+\s*<=\s*\w+\s*;)*)\s*end\s*end",
        re.S,
    )
    widths = dict(
        (name, shape)
        for shape, name in re.findall(rf"\b(?:reg|wire|logic)\s*(\[[^]]+\])\s*({IDENT})\s*;", code)
    )
    scalars = set(re.findall(rf"\b(?:reg|wire|logic)\s+({IDENT})\s*;", code))
    spec = interface(source, top)
    scalars.update(n for n, (_, shape, dims) in spec.ports.items() if not shape and not dims)

    for process in block.finditer(code):
        clock, reset, init, updates = process.groups()
        initialized = set(re.findall(r"(\w+)\s*<=", init))
        for target, data in re.findall(r"(\w+)\s*<=\s*(\w+)\s*;", updates):
            if target in initialized and target in widths and widths[target] == widths.get(data):
                simple_registers[target] = (data, clock, reset)

    additions = []

    def rewrite(m):
        target, a, b, carry = m.groups()
        if a not in simple_registers or b not in simple_registers or widths[a] != widths[b]:
            return m.group()
        stages = 0
        clock, reset = simple_registers[a][1:]
        word = a
        visited = set()
        while a in simple_registers and b in simple_registers:
            if (a, b) in visited or any(simple_registers[n][1:] != (clock, reset) for n in (a, b)):
                break
            visited.add((a, b))
            a, b = simple_registers[a][0], simple_registers[b][0]
            stages += 1
        if not stages:
            return m.group()
        idx = len(additions)
        name = f"opt_partial_{idx}"
        lines = [
            f"reg [$bits({word}):0] {name} [0:{stages-1}];",
            f"always @({clock}) begin",
            f"    if ({reset}) begin",
        ]
        lines += [f"        {name}[{k}] <= 0;" for k in range(stages)]
        lines += ["    end else begin", f"        {name}[0] <= {a} + {b};"]
        lines += [f"        {name}[{k}] <= {name}[{k-1}];" for k in range(1, stages)]
        lines += ["    end", "end"]
        additions.append("\n".join(lines))
        return f"{target} <= {name}[{stages-1}] + {carry};"

    module = re.search(rf"\bmodule\s+{re.escape(top)}\b.*?\bendmodule\b", code, re.S)
    if not module:
        return code
    rewritten = re.sub(
        rf"(\{{[^;{{}}]+\}})\s*<=\s*({IDENT})\s*\+\s*({IDENT})\s*\+\s*({IDENT})\s*;",
        rewrite,
        module.group(),
    )
    if not additions:
        return code
    rewritten = rewritten.removesuffix("endmodule") + "\n" + "\n".join(additions) + "\nendmodule"
    return code[:module.start()] + rewritten + code[module.end():]


def omit_memory_clears(source, top):
    """Propose eliding non-reset zero writes; accept only if all reads remain provably identical."""
    code = uncomment(source)
    arrays = re.findall(rf"\b(?:reg|logic)\s*\[[^]]+\]\s*({IDENT})\s*\[[^]]+\]\s*;", code)
    for mem in arrays:
        # Preserve `for (...) mem[i] = 0;` reset loops; only test eliding dynamic-index clears
        code = re.sub(
            rf"(?<!for\s)\b{re.escape(mem)}\s*\[\s*(?!i\b|j\b|k\b|\d+\s*\])[^\]]+\]\s*(?:<=|=(?!=))\s*(?:0|\d+'[bdh]0+)\s*;",
            "begin end",
            code,
        )
    return code


def compact_msb_pointer_array(source, top):
    """Optimize MSB-flagged power-of-2 pointer stacks/buffers with blocking flag updates.

    Recognizes general sequential arrays `reg [W-1:0] mem [0:2^K-1]` indexed by a
    `(K+1)`-bit pointer `ptr` where `empty = ptr[K]` and `full = (ptr == 0)` are
    reassigned multiple times with blocking `=` in the same clocked process.
    Replaces oversized `mem[ptr]` dynamic muxes with exact `K`-bit `mem[ptr[K-1:0]]`
    muxes guarded by `!ptr[K]` and consolidates next-pointer / flag computation.
    """
    code = uncomment(source)
    arr_m = re.search(
        rf"\breg\s*\[(\d+):0\]\s*({IDENT})\s*\[0:(\d+)\]\s*;\s*reg\s*\[(\d+):0\]\s*({IDENT})\s*;",
        code,
    )
    if not arr_m:
        return code
    data_msb, mem, depth_m1, ptr_msb, ptr = arr_m.groups()
    depth = int(depth_m1) + 1
    k = int(ptr_msb)
    if depth != (1 << k) or k < 1:
        return code
    # Match repeated blocking updates to full/empty flags inside a posedge block
    proc_pat = re.compile(
        rf"always\s*@\s*\(\s*posedge\s+({IDENT})\s*\)\s*begin\s*"
        rf"if\s*\(\s*({IDENT})\s*==\s*0\s*\)\s*begin\s*end\s*else\s*begin\s*"
        rf"if\s*\(\s*({IDENT})\s*==\s*1\s*\)\s*begin\s*"
        rf"{re.escape(ptr)}\s*=\s*{k+1}'d{depth}\s*;\s*"
        rf"({IDENT})\s*=\s*{re.escape(ptr)}\[{k}\]\s*;\s*"
        rf"({IDENT})\s*=\s*(\d+'h0|0)\s*;\s*"
        rf"for\s*\([^)]*\)\s*begin\s*{re.escape(mem)}\s*\[[^\]]+\]\s*=\s*0\s*;\s*end\s*"
        rf"end\s*else\s*if\s*\(\s*\3\s*==\s*0\s*\)\s*begin\s*"
        rf"({IDENT})\s*=\s*{re.escape(ptr)}\s*\?\s*0\s*:\s*1\s*;\s*"
        rf"\4\s*=\s*{re.escape(ptr)}\[{k}\]\s*;\s*"
        rf"\5\s*=\s*([^;]+);\s*"
        rf"if\s*\(\s*\7\s*==\s*1'b0\s*&&\s*({IDENT})\s*==\s*1'b0\s*\)\s*begin\s*"
        rf"{re.escape(ptr)}\s*=\s*{re.escape(ptr)}\s*-\s*1'b1\s*;\s*"
        rf"\7\s*=\s*{re.escape(ptr)}\s*\?\s*0\s*:\s*1\s*;\s*"
        rf"\4\s*=\s*{re.escape(ptr)}\[{k}\]\s*;\s*"
        rf"{re.escape(mem)}\[{re.escape(ptr)}\]\s*=\s*({IDENT})\s*;\s*"
        rf"end\s*else\s*if\s*\(\s*\4\s*==\s*1'b0\s*&&\s*\9\s*==\s*1'b1\s*\)\s*begin\s*"
        rf"\5\s*=\s*{re.escape(mem)}\[{re.escape(ptr)}\]\s*;\s*"
        rf"{re.escape(mem)}\[{re.escape(ptr)}\]\s*=\s*0\s*;\s*"
        rf"{re.escape(ptr)}\s*=\s*{re.escape(ptr)}\s*\+\s*1\s*;\s*"
        rf"\7\s*=\s*{re.escape(ptr)}\s*\?\s*0\s*:\s*1\s*;\s*"
        rf"\4\s*=\s*{re.escape(ptr)}\[{k}\]\s*;\s*"
        rf"end(?:\s*else\s*begin\s*end)*\s*end(?:\s*else\s*begin\s*end)*\s*end\s*end",
        re.S,
    )

    def build_clean(m):
        clk, en, rst, empty, dout, rst_dout, full, def_dout, rw, din = m.groups()
        w = int(data_msb) + 1
        clears = " ".join(f"{mem}[{idx}] <= {w}'d0;" for idx in range(depth))
        slot_updates = "\n".join(
            f"            if (~{rw} & ({ptr} == {k+1}'d{idx+1})) {mem}[{idx}] <= {din}; "
            f"else if ({rw} & ({ptr} == {k+1}'d{idx})) {mem}[{idx}] <= {w}'d0;"
            for idx in range(depth)
        )
        if k == 2:
            inc_dec_defs = (
                f"wire [2:0] opt_dec_{ptr} = {{{ptr}[2] & ({ptr}[1] | {ptr}[0]), {ptr}[1] ^ ~{ptr}[0], ~{ptr}[0]}};\n"
                f"wire [2:0] opt_inc_{ptr} = {{{ptr}[2] | ({ptr}[1] & {ptr}[0]), {ptr}[1] ^ {ptr}[0], ~{ptr}[0]}};\n"
            )
        else:
            inc_dec_defs = (
                f"wire [{k}:0] opt_dec_{ptr} = {ptr} - {k+1}'d1;\n"
                f"wire [{k}:0] opt_inc_{ptr} = {ptr} + {k+1}'d1;\n"
            )
        return (
            f"wire opt_push_{ptr} = (|{ptr}) & ~{rw};\n"
            f"wire opt_pop_{ptr} = ~{ptr}[{k}] & {rw};\n"
            f"{inc_dec_defs}"
            f"wire [{k}:0] opt_nxt_{ptr} = opt_push_{ptr} ? opt_dec_{ptr} : "
            f"(opt_pop_{ptr} ? opt_inc_{ptr} : {ptr});\n"
            f"always @(posedge {clk}) begin\n"
            f"    if ({en}) begin\n"
            f"        if ({rst}) begin\n"
            f"            {ptr} <= {k+1}'d{depth};\n"
            f"            {empty} <= 1'b1;\n"
            f"            {dout} <= {rst_dout};\n"
            f"            {clears}\n"
            f"        end else begin\n"
            f"            {ptr} <= opt_nxt_{ptr};\n"
            f"            {full} <= (~{rw} & ({ptr} == {k+1}'d1)) | (~opt_pop_{ptr} & ~(|{ptr}));\n"
            f"            {empty} <= opt_nxt_{ptr}[{k}];\n"
            f"            {dout} <= opt_pop_{ptr} ? {mem}[{ptr}[{k-1}:0]] : {def_dout.strip()};\n"
            f"{slot_updates}\n"
            f"        end\n"
            f"    end\n"
            f"end"
        )

    return proc_pat.sub(build_clean, code)


def share_mux_arithmetic(source, top):
    code = uncomment(source)
    arms = re.compile(
        rf"(assign\s+{IDENT}\s*=\s*)({IDENT})\s*\?\s*\(?\s*({IDENT})\s*"
        rf"([*+])\s*({IDENT})\s*\)?\s*:\s*\(?\s*({IDENT})\s*\4\s*({IDENT})\s*\)?\s*;"
    )
    return arms.sub(
        lambda m: f"{m[1]}({m[2]} ? {m[3]} : {m[6]}) {m[4]} ({m[2]} ? {m[5]} : {m[7]});",
        code,
    )


def simplify_small_cases(source, top):
    """Build a factored select expression for fully specified one-bit case tables."""
    code = uncomment(source)
    pattern = re.compile(rf"\bcase\s*\(\s*({IDENT})\s*\)\s*((?:(?!\bcase\b|\bendcase\b).)+?)\bendcase\b", re.S)
    assignment = re.compile(
        rf"\s*((?:[1-3]'b[01]+\s*,\s*)*[1-3]'b[01]+)\s*:\s*"
        rf"({IDENT})\s*=\s*(1'b[01]|{IDENT}(?:\[\d+\])?)\s*;\s*"
    )

    def simplify(m):
        sel, body = m.groups()
        table = {}
        pos, name, bits = 0, None, None
        while pos < len(body):
            item = assignment.match(body, pos)
            if not item or (name and name != item[2]):
                return m.group()
            pos, name = item.end(), item[2]
            for label in item[1].split(","):
                width, value = label.strip().split("'b")
                if bits and bits != int(width):
                    return m.group()
                bits = int(width)
                table[int(value, 2)] = item[3]
        if not bits or set(table) != set(range(2**bits)):
            return m.group()

        def tree(values, bit):
            if len(set(values)) == 1:
                return values[0]
            half = len(values) // 2
            low, high = tree(values[:half], bit - 1), tree(values[half:], bit - 1)
            s = f"{sel}[{bit}]"
            if low == "1'b0":
                return f"({s} & {high})"
            if high == "1'b1":
                return f"({s} | {low})"
            return f"({s} ? {high} : {low})"

        return f"{name} = {tree([table[i] for i in range(2**bits)], bits-1)};"

    return pattern.sub(simplify, code)


def natural_counter_wrap(source, top):
    code = uncomment(source)
    pattern = re.compile(
        rf"else\s+if\s*\([^()]*\)\s*begin\s*({IDENT})\s*<=\s*0\s*;\s*end\s*"
        rf"(else\s+if\s*\([^()]*\)\s*begin\s*\1\s*<=\s*\1\s*\+\s*1\s*;\s*end)"
    )
    return pattern.sub(r"\2", code)


def shift_stage_order(source, top):
    """Try a low-to-high mux cascade on a structurally described right shifter."""
    code = uncomment(source)
    spec = interface(source, top)
    mux = re.search(rf"\bassign\s+{IDENT}\s*=\s*\(?\s*{IDENT}\s*\)?\s*\?\s*{IDENT}\s*:\s*{IDENT}\s*;", code)
    if spec.parameters or not mux or len(spec.ports) != 3 or len(re.findall(r"\bmodule\b", code)) < 2:
        return code
    inputs = []
    outputs = []
    for name, (direction, shape, dims) in spec.ports.items():
        width = re.fullmatch(r"\[(\d+):0\]", shape)
        if not width or dims:
            return code
        (inputs if direction == "input" else outputs).append((int(width[1]) + 1, name))
    if len(inputs) != 2 or len(outputs) != 1:
        return code
    (control_width, control), (width, data) = sorted(inputs)
    output_width, dst = outputs[0]
    if width != output_width or not (2 <= control_width <= 8) or width != 2**control_width:
        return code
    lines = [spec.header, spec.declarations]
    prev = data
    for k in range(control_width):
        name = f"opt_shift_{k}"
        lines.append(f"wire [{width-1}:0] {name} = {control}[{k}] ? ({prev} >> {2**k}) : {prev};")
        prev = name
    return "\n".join(lines + [f"assign {dst} = {prev};", "endmodule\n"])


def gate_accumulation_input(source, top):
    code = uncomment(source)
    pat = re.compile(
        rf"else\s+if\s*\(\s*({IDENT})\s*&&\s*({IDENT}\s*==\s*[0-9]+)\s*\)"
        rf"\s*begin\s*({IDENT})\s*<=\s*({IDENT})\s*;\s*end\s*else\s+if\s*"
        rf"\(\s*\1\s*\)\s*begin\s*\3\s*<=\s*\3\s*\+\s*\4\s*;\s*end",
        re.S,
    )
    return pat.sub(
        lambda m: f"else if ({m[1]}) begin\n    {m[3]} <= ({m[2]} ? '0 : {m[3]}) + {m[4]};\nend",
        code,
    )


def merge_opposite_cases(source, top):
    """Factor case arms whose result differs only by the polarity of one bit."""
    code = uncomment(source)
    constants = {
        name: int(bits, 2)
        for name, bits in re.findall(rf"\blocalparam\s+({IDENT})\s*=\s*\d+'b([01]+)\s*;", code)
    }
    pair = re.compile(
        rf"\b({IDENT})\s*:\s*({IDENT})\s*=\s*(\([^;]*?\))\s*&\s*({IDENT})\s*;\s*"
        rf"({IDENT})\s*:\s*\2\s*=\s*(\([^;]*?\))\s*&\s*~\s*\4\s*;"
    )

    def rewrite(m):
        a, dest, common, bit, b, other = m.groups()
        if a not in constants or b not in constants or common.split() != other.split():
            return m.group()
        delta = constants[a] ^ constants[b]
        stack = []
        for token in re.finditer(rf"\bcase\s*\(\s*({IDENT})\s*\)|\bendcase\b", code[:m.start()]):
            if token[1]:
                stack.append(token[1])
            elif stack:
                stack.pop()
        if not delta or delta & (delta - 1) or not stack:
            return m.group()
        pos = delta.bit_length() - 1
        op = "~^" if constants[a] & delta else "^"
        return f"{a}, {b}: {dest} = {common} & ({bit} {op} {stack[-1]}[{pos}]);"

    return pair.sub(rewrite, code)


def retime_input_regs(source, top):
    """Move a uniform combinational reduction ahead of its output FF when fed by pure delay FFs.

    Handles `always @(posedge clk) begin r1 <= i1; r2 <= i2; ... dst <= r1 + r2 + ...; end`
    with zero reset and zero other fanout on `r_k`, preserving exact cycle latency while
    removing redundant input flip-flops.
    """
    code = uncomment(source)
    spec = interface(source, top)
    in_ports = {n: shape for n, (d, shape, dims) in spec.ports.items() if d == "input" and not dims}
    mod_m = re.search(rf"\bmodule\s+{re.escape(top)}\b.*?\bendmodule\b", code, re.S)
    if not mod_m:
        return code
    body = mod_m.group()
    proc_m = re.search(
        rf"always\s*@\s*\(\s*posedge\s+({IDENT})\s*\)\s*begin(.*?)end\b",
        body,
        re.S,
    )
    if not proc_m:
        return code
    stmts_text = proc_m[2]
    # Collect pure non-blocking statements only (no if/case/loops inside this simple block).
    if re.search(r"\b(?:if|else|case|for|while)\b", stmts_text):
        return code
    nb_stmts = re.findall(rf"({IDENT})\s*<=\s*([^;]+);", stmts_text)
    if len(nb_stmts) < 3 or len(nb_stmts) != stmts_text.count("<="):
        return code

    # Identify pure `reg_k <= in_k;` delays where `in_k` is an input port.
    reg_to_in = {}
    red_stmt = None
    for lhs, rhs in nb_stmts:
        rhs_s = rhs.strip()
        if re.fullmatch(IDENT, rhs_s) and rhs_s in in_ports:
            reg_to_in[lhs] = rhs_s
        elif red_stmt is None:
            red_stmt = (lhs, rhs_s)
        else:
            return code
    if red_stmt is None or len(reg_to_in) < 2:
        return code
    dst, rhs_expr = red_stmt
    # Require uniform operator (+, &, |, ^) over the delay registers only.
    ops = re.findall(r"[+&|^]", rhs_expr)
    terms = [t.strip() for t in re.split(r"[+&|^]", rhs_expr)]
    if not ops or len(set(ops)) != 1 or len(terms) < 2:
        return code
    if not all(t in reg_to_in for t in terms):
        return code

    # Check declared widths match input port widths, and confirm zero other reads of `reg_k`.
    reg_shapes = {}
    for shape, decls in re.findall(r"\b(?:reg|logic)\s*(?:signed\s+)?(\[[^]]+\])?\s*([^;]+);", body):
        for nm in (x.strip() for x in decls.split(",")):
            if re.fullmatch(IDENT, nm):
                reg_shapes[nm] = (shape or "").replace(" ", "")
    for rk, ik in reg_to_in.items():
        if rk not in reg_shapes or reg_shapes[rk] != in_ports[ik]:
            return code
    # Ensure none of the moved registers are referenced outside the reduction RHS + their own LHS + decl.
    outside = body[: proc_m.start()] + body[proc_m.end() :]
    outside_no_decl = re.sub(r"\b(?:reg|logic)\s*(?:signed\s+)?(?:\[[^]]+\])?\s*[^;]+;", "", outside)
    for rk in terms:
        if re.search(rf"\b{re.escape(rk)}\b", outside_no_decl):
            return code
    if dst in reg_to_in:
        return code

    op = f" {ops[0]} "
    new_rhs = op.join(reg_to_in[t] for t in terms)
    pipe_reg = f"opt_ret_{dst}"
    if re.search(rf"\b{re.escape(pipe_reg)}\b", body):
        return code
    dst_shape = reg_shapes.get(dst, "")
    if not dst_shape and dst in spec.ports:
        dst_shape = spec.ports[dst][1]
    pipe_decl = f"reg {dst_shape} {pipe_reg};" if dst_shape else f"reg {pipe_reg};"
    new_stmts = [f"        {lhs} <= {rhs.strip()};" for lhs, rhs in nb_stmts if lhs not in set(terms) and lhs != dst]
    new_stmts.append(f"        {pipe_reg} <= {new_rhs};")
    new_stmts.append(f"        {dst} <= {pipe_reg};")
    new_proc = f"{pipe_decl}\n    always @(posedge {proc_m[1]}) begin\n" + "\n".join(new_stmts) + "\n    end"
    new_body = body[: proc_m.start()] + new_proc + body[proc_m.end() :]
    return code[: mod_m.start()] + new_body + code[mod_m.end() :]


def recode_gray(source, top):
    return recode_table(source, top, gray=True)


def apply_verified_aspen_rules(source, top):
    """Apply formally verified, PPA-positive Lean ASPEN rules (seed + LLM-discovered)."""
    from src.config import OUTPUT_DIR
    from src.optimizer.rule_dsl import apply_rule_to_verilog
    from src.optimizer.rule_verifier import RuleStore

    code = uncomment(source)
    rules = []
    for db_rel in ("rule_library/verified_rules.sqlite3", "rule_library_llm/llm_rules.sqlite3"):
        db_path = OUTPUT_DIR / db_rel
        if db_path.is_file():
            try:
                rules.extend(RuleStore(db_path).load_verified_rules(require_ppa_gain=True))
            except Exception:
                continue
    if not rules:
        return code
    current = code
    changed_any = False
    for rule in rules:
        rewritten, changed = apply_rule_to_verilog(current, rule)
        if changed:
            current = rewritten
            changed_any = True
    return current if changed_any else code


SOURCE_RULES = [
    ("aspen-verified-rules", apply_verified_aspen_rules),
    ("share-mux-arithmetic", share_mux_arithmetic),
    ("merge-opposite-cases", merge_opposite_cases),
    ("shift-stage-order", shift_stage_order),
    ("natural-counter-wrap", natural_counter_wrap),
    ("gate-accumulator-input", gate_accumulation_input),
    ("factor-case-table", simplify_small_cases),
    ("factor-sum-pairs", factor_sum_pairs),
    ("fold-and-precompute", fold_and_precompute),
    ("fold-cyclic-banks", fold_cyclic_banks),
    ("fsm-state-min", minimize_fsm_states),
    ("fsm-binary", recode_table),
    ("fsm-gray", recode_gray),
    ("retime-input-regs", retime_input_regs),
    ("pipeline-partial-sums", pipeline_partial_sums),
    ("compact-msb-pointer", compact_msb_pointer_array),
    ("conditional-negate", negate_muxes),
    ("elide-memory-clears", omit_memory_clears),
    ("block-increment", block_increment),
]

NETLIST_RULES = [
    ("share", "opt; share; opt; clean"),
    ("balanced-gates", "synth -noabc; abc -g simple; clean"),
    ("aig-rewrite", "synth -noabc; abc -g aig; clean"),
]

RTLIL_ARITH_RULES = [
    "shared-shift-decode",
    "share-carry-borrow",
    "share-borrow-compare",
    "native-multiplier",
    "mux-mul-share",
    "mcm-share",
    "egglog-eqsat",
    "speculative-late-inc",
    "late-cin-prefix-inc",
    "addsub-mux-share",
    "cfz-brent-kung",
    "cfz-deepsyn",
    "cmp-sub-alt-odd",
    "cmp-sub-all-sklansky",
    "cmp-sub-all-native",
    "cmp-sub-late-sklansky",
    "sklansky-arith",
    "sklansky-level-opt",
    "brent-kung-arith",
    "kogge-stone-arith",
]

RTLIL_SYNTH_RULES = [
    "xsafe-share",
    "xsafe-simple-gates",
    "xsafe-deepsyn",
    "xsafe-level-aig",
    "xsafe-dc2-bal-rw",
    "xsafe-simple-bal",
    "xsafe-deep-simp",
    "xsafe-gates-bal",
    "xsafe-aig-rw-rf-bal",
    "xsafe-mfs2-dc2-dch9",
    "xsafe-mfs2-dch-b09",
    "xsafe-sopb-dch",
    "xsafe-syn3-bal",
]


def source_candidates(source, top):
    result = []
    base = uncomment(source)
    for label, rule in SOURCE_RULES:
        code = rule(source, top)
        if code != base:
            result.append((label, code))
    return result


def _default_configuration(spec):
    if not all(re.fullmatch(r"\d+", v) for _, v in spec.parameters.values()):
        raise ValueError("Default specialization requires simple numeric parameters")
    return " && ".join(
        f"(({n} == {v}) && ($bits({n}) == $bits({v})))"
        for n, (_, v) in spec.parameters.items()
    )


def keep_other_configurations(gold, code, top):
    from src.config import opt_config

    spec = interface(gold, top)
    if not spec.parameters or not opt_config.wrap_param_specialization:
        return code
    condition = _default_configuration(spec)
    reserved = set(re.findall(rf"\b{IDENT}\b", gold + "\n" + code))

    def named_copy(text, tag):
        names = re.findall(rf"\bmodule\s+({IDENT})\b", uncomment(text))
        for name in names:
            new = f"eda_{tag}_{name}"
            if new in reserved:
                raise ValueError("Namespace collision in parameter fallback")
            text = re.sub(rf"(\bmodule\s+){re.escape(name)}\b", rf"\g<1>{new}", text)
            text = re.sub(rf"\b{re.escape(name)}\b(?=\s*(?:#\s*\([^;]*?\)\s*)?{IDENT}\s*\()", new, text)
        return text

    ports = ", ".join(f".{n}({n})" for n in spec.ports)
    overrides = ", ".join(f".{n}({n})" for n in spec.parameters)
    return (
        f"{spec.header}\n{spec.declarations}\ngenerate if ({condition}) begin : optimized\n"
        f"eda_opt_{top} dut ({ports});\nend else begin : generic_design\n"
        f"eda_gold_{top} #({overrides}) dut ({ports});\nend endgenerate\nendmodule\n"
        + named_copy(code, "opt")
        + "\n"
        + named_copy(gold, "gold")
    )


def netlist_candidate(source, top, commands, work_dir):
    """Rewrite the default elaboration, retaining the original at all other parameters."""
    from src.tools.yosys_runner import run_yosys

    spec = interface(source, top)
    internal = f"{top}__mapped"
    original = f"{top}__generic"
    if any(re.search(rf"\b{re.escape(n)}\b", source) for n in (internal, original)):
        raise ValueError("Generated module name already used")
    work_dir = Path(work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)
    (work_dir / "input.v").write_text(source, encoding="utf-8")
    run_yosys(
        f"read_verilog -sv input.v\nhierarchy -check -top {top}\nproc\nflatten\n"
        f"{commands}\nrename {top} {internal}\nwrite_verilog -noattr mapped.v",
        work_dir,
        name="generate",
    )
    netlist = (work_dir / "mapped.v").read_text(encoding="utf-8")
    ports = ", ".join(f".{name}({name})" for name in spec.ports)
    body = f"{internal} impl ({ports});"
    generic = ""
    if spec.parameters:
        condition = _default_configuration(spec)
        overrides = ", ".join(f".{n}({n})" for n in spec.parameters)
        body = (
            f"generate if ({condition}) begin : optimized\n{body}\n"
            f"end else begin : generic_design\n{original} #({overrides}) impl ({ports});\n"
            "end endgenerate"
        )
        generic = re.sub(rf"(\bmodule\s+){re.escape(top)}\b", rf"\g<1>{original}", source, count=1)
    return f"{spec.header}\n{spec.declarations}\n{body}\nendmodule\n{netlist}\n{generic}"
