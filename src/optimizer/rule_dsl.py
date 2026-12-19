"""Constrained combinational expression DSL and safe pattern rewriter for Lean ASPEN.

Zero `eval`/`exec`: every rule is a validated JSON AST over fixed-width bitvector ops,
supporting formal multi-width Yosys verification and safe Verilog `assign` rewriting.
"""

from dataclasses import dataclass
import re

from src.utils.verilog_helper import IDENT, uncomment


ALLOWED_UNARY = {"not": "~", "neg": "-"}
ALLOWED_BINARY = {
    "add": "+",
    "sub": "-",
    "mul": "*",
    "and": "&",
    "or": "|",
    "xor": "^",
    "shl": "<<",
    "shr": ">>",
}
ALLOWED_TERNARY = {"mux"}
ALLOWED_OPS = set(ALLOWED_UNARY) | set(ALLOWED_BINARY) | ALLOWED_TERNARY
MAX_DEPTH = 6
MAX_NODES = 24
VAR_NAME_RE = re.compile(r"^[A-Z][A-Z0-9_]{0,15}$")


@dataclass(frozen=True)
class RuleSpec:
    name: str
    lhs: dict
    rhs: dict
    signed_modes: tuple[bool, ...] = (False, True)
    conditions: str = "Fixed-width 2-state combinational arithmetic; no explicit x/z."
    source: str = "seed"


def _walk(node, depth=0):
    if depth > MAX_DEPTH:
        raise ValueError(f"Expression exceeds max depth {MAX_DEPTH}")
    if not isinstance(node, dict):
        raise ValueError("AST node must be a dict")
    if set(node) == {"var"}:
        name = node["var"]
        if not isinstance(name, str) or not VAR_NAME_RE.fullmatch(name):
            raise ValueError(f"Invalid pattern variable name: {name!r}")
        return 1, {name}, set()
    if set(node) == {"const"}:
        val = node["const"]
        if not isinstance(val, int) or isinstance(val, bool) or not 0 <= val <= 0xFFFF:
            raise ValueError(f"Invalid integer constant: {val!r}")
        return 1, set(), set()
    if set(node) == {"op", "args"}:
        op = node["op"]
        args = node["args"]
        if op not in ALLOWED_OPS or not isinstance(args, list):
            raise ValueError(f"Unsupported op or invalid args: {op!r}")
        arity = 1 if op in ALLOWED_UNARY else (2 if op in ALLOWED_BINARY else 3)
        if len(args) != arity:
            raise ValueError(f"Op '{op}' expects {arity} args, got {len(args)}")
        total = 1
        vars_seen = set()
        ops_seen = {op}
        for arg in args:
            cnt, vs, os_ = _walk(arg, depth + 1)
            total += cnt
            vars_seen |= vs
            ops_seen |= os_
        if total > MAX_NODES:
            raise ValueError(f"Expression exceeds max nodes {MAX_NODES}")
        return total, vars_seen, ops_seen
    raise ValueError(f"Invalid AST node keys: {sorted(node)}")


def validate_rule_spec(spec: RuleSpec):
    if not re.fullmatch(r"[a-z][a-z0-9_\-]{1,48}", spec.name):
        raise ValueError(f"Invalid rule name: {spec.name!r}")
    _, lhs_vars, lhs_ops = _walk(spec.lhs)
    _, rhs_vars, rhs_ops = _walk(spec.rhs)
    if not lhs_vars:
        raise ValueError("LHS must reference at least one pattern variable")
    unbound = rhs_vars - lhs_vars
    if unbound:
        raise ValueError(f"RHS contains unbound variables: {sorted(unbound)}")
    if not spec.signed_modes or any(not isinstance(m, bool) for m in spec.signed_modes):
        raise ValueError("signed_modes must be a non-empty tuple of booleans")
    return sorted(lhs_vars), sorted(lhs_ops | rhs_ops)


def expr_to_verilog(node, width=None, *, var_map=None):
    """Emit parenthesized Verilog expression from validated AST."""
    if "var" in node:
        name = node["var"]
        return var_map[name] if var_map else name
    if "const" in node:
        val = int(node["const"])
        return f"{width}'d{val}" if width is not None else str(val)
    op = node["op"]
    args = [expr_to_verilog(a, width=width, var_map=var_map) for a in node["args"]]
    if op in ALLOWED_UNARY:
        return f"({ALLOWED_UNARY[op]}{args[0]})"
    if op in ALLOWED_BINARY:
        return f"({args[0]} {ALLOWED_BINARY[op]} {args[1]})"
    if op == "mux":
        return f"({args[0]} ? {args[1]} : {args[2]})"
    raise ValueError(f"Unsupported op: {op}")


# --- Safe recursive-descent parser for simple combinational Verilog RHS expressions ---

_TOKEN_RE = re.compile(
    r"\s*(?:"
    r"(?P<num>\d+'[bdhBDH][0-9a-fA-F_]+|\d+)"
    r"|(?P<op><<|>>|[+\-*&|^~?:()])"
    r"|(?P<id>[a-zA-Z_][a-zA-Z0-9_$]*)"
    r")"
)


def _tokenize(text):
    tokens = []
    pos = 0
    while pos < len(text):
        if text[pos].isspace():
            pos += 1
            continue
        m = _TOKEN_RE.match(text, pos)
        if not m:
            raise ValueError(f"Unsupported token near {text[pos:pos+16]!r}")
        if m.group("num") is not None:
            raw = m.group("num").replace("_", "")
            if "'" in raw:
                _, lit = raw.split("'", 1)
                base = {"b": 2, "d": 10, "h": 16}[lit[0].lower()]
                tokens.append(("NUM", int(lit[1:], base)))
            else:
                tokens.append(("NUM", int(raw)))
        elif m.group("op") is not None:
            tokens.append(("OP", m.group("op")))
        else:
            tokens.append(("ID", m.group("id")))
        pos = m.end()
    return tokens


class _ExprParser:
    def __init__(self, tokens):
        self.tokens = tokens
        self.pos = 0

    def peek(self):
        return self.tokens[self.pos] if self.pos < len(self.tokens) else None

    def consume(self, kind=None, val=None):
        tok = self.peek()
        if tok is None or (kind and tok[0] != kind) or (val and tok[1] != val):
            raise ValueError(f"Unexpected token {tok!r}")
        self.pos += 1
        return tok

    def parse(self):
        node = self.parse_ternary()
        if self.peek() is not None:
            raise ValueError(f"Trailing token {self.peek()!r}")
        return node

    def parse_ternary(self):
        cond = self.parse_bitor()
        if self.peek() == ("OP", "?"):
            self.consume("OP", "?")
            t_branch = self.parse_ternary()
            self.consume("OP", ":")
            f_branch = self.parse_ternary()
            return {"op": "mux", "args": [cond, t_branch, f_branch]}
        return cond

    def parse_bitor(self):
        node = self.parse_bitxor()
        while self.peek() == ("OP", "|"):
            self.consume()
            node = {"op": "or", "args": [node, self.parse_bitxor()]}
        return node

    def parse_bitxor(self):
        node = self.parse_bitand()
        while self.peek() == ("OP", "^"):
            self.consume()
            node = {"op": "xor", "args": [node, self.parse_bitand()]}
        return node

    def parse_bitand(self):
        node = self.parse_shift()
        while self.peek() == ("OP", "&"):
            self.consume()
            node = {"op": "and", "args": [node, self.parse_shift()]}
        return node

    def parse_shift(self):
        node = self.parse_add()
        while self.peek() in (("OP", "<<"), ("OP", ">>")):
            _, op = self.consume()
            node = {"op": "shl" if op == "<<" else "shr", "args": [node, self.parse_add()]}
        return node

    def parse_add(self):
        node = self.parse_mul()
        while self.peek() in (("OP", "+"), ("OP", "-")):
            _, op = self.consume()
            node = {"op": "add" if op == "+" else "sub", "args": [node, self.parse_mul()]}
        return node

    def parse_mul(self):
        node = self.parse_unary()
        while self.peek() == ("OP", "*"):
            self.consume()
            node = {"op": "mul", "args": [node, self.parse_unary()]}
        return node

    def parse_unary(self):
        if self.peek() == ("OP", "~"):
            self.consume()
            return {"op": "not", "args": [self.parse_unary()]}
        if self.peek() == ("OP", "-"):
            self.consume()
            return {"op": "neg", "args": [self.parse_unary()]}
        return self.parse_primary()

    def parse_primary(self):
        tok = self.peek()
        if tok is None:
            raise ValueError("Unexpected end of expression")
        if tok == ("OP", "("):
            self.consume()
            node = self.parse_ternary()
            self.consume("OP", ")")
            return node
        if tok[0] == "NUM":
            self.consume()
            return {"const": tok[1]}
        if tok[0] == "ID":
            self.consume()
            return {"id": tok[1]}
        raise ValueError(f"Unsupported primary token {tok!r}")


def parse_verilog_expr(text):
    return _ExprParser(_tokenize(text)).parse()


def match_pattern(pattern, expr, env=None):
    """Structurally match a RuleSpec AST pattern against a parsed Verilog expr."""
    env = dict(env or {})
    if "var" in pattern:
        v = pattern["var"]
        if v in env:
            return env if env[v] == expr else None
        env[v] = expr
        return env
    if "const" in pattern:
        return env if expr == {"const": pattern["const"]} else None
    if "op" in pattern and expr.get("op") == pattern["op"]:
        p_args = pattern["args"]
        e_args = expr.get("args", [])
        if len(p_args) != len(e_args):
            return None
        for pa, ea in zip(p_args, e_args):
            env = match_pattern(pa, ea, env)
            if env is None:
                return None
        return env
    return None


def instantiate_pattern(pattern, env):
    if "var" in pattern:
        return env[pattern["var"]]
    if "const" in pattern:
        return {"const": pattern["const"]}
    return {"op": pattern["op"], "args": [instantiate_pattern(a, env) for a in pattern["args"]]}


def _concrete_to_verilog(node):
    if "id" in node:
        return node["id"]
    if "const" in node:
        return str(node["const"])
    op = node["op"]
    args = [_concrete_to_verilog(a) for a in node["args"]]
    if op in ALLOWED_UNARY:
        return f"({ALLOWED_UNARY[op]}{args[0]})"
    if op in ALLOWED_BINARY:
        return f"({args[0]} {ALLOWED_BINARY[op]} {args[1]})"
    if op == "mux":
        return f"({args[0]} ? {args[1]} : {args[2]})"
    raise ValueError(f"Unsupported concrete op: {op}")


def _rewrite_bottom_up(expr, rule):
    if "op" in expr:
        new_args = []
        changed = False
        for a in expr["args"]:
            na, ch = _rewrite_bottom_up(a, rule)
            new_args.append(na)
            changed = changed or ch
        if changed:
            expr = {"op": expr["op"], "args": new_args}
    else:
        changed = False
    env = match_pattern(rule.lhs, expr)
    if env is not None:
        return instantiate_pattern(rule.rhs, env), True
    return expr, changed


def _expr_ids(node):
    if "id" in node:
        return {node["id"]}
    if "op" in node:
        out = set()
        for a in node["args"]:
            out |= _expr_ids(a)
        return out
    return set()


def _declared_widths(clean_src):
    """Collect simple declared widths & signed flags to avoid width-changing rewrites."""
    info = {}
    kw_stop = r"(?=\s*(?:;\)|;|\)|\b(?:input|output|inout|wire|reg|logic|parameter|localparam)\b))"
    pattern = re.compile(
        r"\b(?:input|output|inout|wire|reg|logic)\s+(?:(?:wire|reg|logic)\s+)?(signed\s+)?(?:\[(\d+):0\]\s+)?([^;)]+?)"
        + kw_stop
    )
    for m in pattern.finditer(clean_src):
        signed = bool(m.group(1))
        width = int(m.group(2)) + 1 if m.group(2) is not None else 1
        for raw in m.group(3).split(","):
            name = raw.strip().rstrip(",").strip()
            if re.fullmatch(IDENT, name):
                info[name] = (width, signed)
    return info


def apply_rule_to_verilog(source, rule: RuleSpec):
    """Apply a formally verified RuleSpec to eligible single-signal `assign` statements.

    Skips designs with explicit x/z literals or mismatched signedness/width operands so
    every emitted candidate stays safe and still proceeds through full design SEC.
    """
    clean = uncomment(source)
    if re.search(r"\b\d*'[bhdx][0-9a-f_]*[xz][0-9a-f_xz]*\b", clean, re.I):
        return source, False
    decls = _declared_widths(clean)
    assign_re = re.compile(rf"(\bassign\s+({IDENT})\s*=\s*)([^;]+)(;)")
    applied = False

    def _replace(match):
        nonlocal applied
        prefix, lhs_name, rhs_text, semi = match.groups()
        try:
            parsed = parse_verilog_expr(rhs_text)
        except ValueError:
            return match.group(0)
        # Skip if any referenced signal is signed when rule isn't signed-verified,
        # or if widths differ on operands (avoid subtle Verilog size-extension bugs).
        ids = _expr_ids(parsed)
        widths = set()
        for ident in ids:
            if ident not in decls:
                return match.group(0)
            w, s = decls[ident]
            if s and True not in rule.signed_modes:
                return match.group(0)
            if not s and False not in rule.signed_modes:
                return match.group(0)
            widths.add(w)
        # Require uniform operand widths or known single-bit mux selector.
        if lhs_name in decls:
            lhs_w, lhs_s = decls[lhs_name]
            if lhs_s and True not in rule.signed_modes:
                return match.group(0)
            if any(w != lhs_w and w != 1 for w in widths):
                return match.group(0)
        rewritten, changed = _rewrite_bottom_up(parsed, rule)
        if not changed:
            return match.group(0)
        applied = True
        return f"{prefix}{_concrete_to_verilog(rewritten)}{semi}"

    new_src = assign_re.sub(_replace, clean)
    return new_src, applied
