"""General deterministic FSM equivalent-state minimization via partition refinement.

Recognizes single-clock Mealy/Moore `case (state)` FSMs with explicit reset and complete
per-state transition tables over a single 1-bit input, computes the minimal Moore/Mealy
equivalence quotient via iterative partition refinement (Hopcroft-style), and re-encodes
states in `ceil(log2(K))` bits while preserving reset and `default:` behavior.

Strictly guarded: leaves source untouched if parsing is ambiguous, if neither state count nor width can shrink,
or if default/output coverage is incomplete. Every candidate still undergoes full formal
equivalence checking before acceptance.
"""

from __future__ import annotations

import math
import re

from src.utils.verilog_helper import IDENT, uncomment


def _parse_int(lit: str) -> int | None:
    s = lit.strip().replace("_", "")
    if re.fullmatch(r"\d+", s):
        return int(s)
    m = re.fullmatch(r"(\d+)'([bBhHdD])([0-9a-fA-F]+)", s)
    if not m:
        return None
    base = {"b": 2, "h": 16, "d": 10}[m[2].lower()]
    try:
        return int(m[3], base)
    except ValueError:
        return None


def minimize_fsm_states(source: str, top: str) -> str:
    """Return a state-minimized FSM rewrite, or `uncomment(source)` if not applicable."""
    code = uncomment(source)
    mod_m = re.search(rf"\bmodule\s+{re.escape(top)}\b.*?\bendmodule\b", code, re.S)
    if not mod_m:
        return code
    body = mod_m.group()

    # 1. Extract localparam state encodings (`localparam A = 3'b000, B = 3'b001, ...;`).
    lp_blocks = re.findall(r"\blocalparam\b(?:\s*\[[^]]+\])?\s*([^;]+);", body, re.S)
    states: dict[str, int] = {}
    for blk in lp_blocks:
        for item in blk.split(","):
            m = re.fullmatch(rf"\s*({IDENT})\s*=\s*([^,]+)\s*", item)
            if not m:
                states = {}
                break
            val = _parse_int(m[2])
            if val is None:
                states = {}
                break
            states[m[1]] = val
        if states:
            break
    if len(states) < 3 or len(set(states.values())) != len(states):
        return code

    # 2. Identify sequential state update `always @(posedge clk ...) if (rst) state <= INIT; else state <= next_state;`.
    seq_m = re.search(
        rf"(?:always|always_ff)\s*@\s*\([^)]*posedge[^)]*\)\s*begin\s*"
        rf"if\s*\(\s*!?\s*{IDENT}\s*\)\s*(?:begin\s*)?"
        rf"({IDENT})\s*<=\s*({IDENT})\s*;\s*(?:end\s*)?"
        rf"else\s*(?:begin\s*)?\1\s*<=\s*({IDENT})\s*;\s*(?:end\s*)?end",
        body,
        re.S,
    )
    if not seq_m:
        return code
    state_reg, rst_state, next_reg = seq_m[1], seq_m[2], seq_m[3]
    if state_reg == next_reg or rst_state not in states:
        return code

    # 3. Match joint or separate declarations without touching other registers.
    wanted = {state_reg, next_reg}
    decls = []
    found = set()
    for decl in re.finditer(
        rf"\b(?:reg|logic)\s*\[\s*(\d+)\s*:\s*0\s*\]\s*({IDENT}(?:\s*,\s*{IDENT})*)\s*;", body
    ):
        names = {n.strip() for n in decl[2].split(",")}
        if not names.intersection(wanted):
            continue
        if not names <= wanted or names & found:
            return code
        decls.append(decl)
        found.update(names)
    if found != wanted or len({int(d[1]) for d in decls}) != 1:
        return code
    msb = int(decls[0][1])
    if max(states.values()).bit_length() > msb + 1:
        return code

    # 4. Extract combinational `always @(*) begin case (state_reg) ... default: ... endcase end`.
    comb_m = re.search(
        rf"(?:always\s*@\s*(?:\(\s*\*\s*\)|\*)|always_comb)\s*begin\s*"
        rf"case\s*\(\s*{re.escape(state_reg)}\s*\)(.+?)endcase\s*end",
        body,
        re.S,
    )
    if not comb_m:
        return code
    case_body = comb_m[1]

    def parse_assigns(block):
        entries = re.findall(rf"({IDENT})\s*=\s*([^;]+);", block)
        if re.sub(rf"{IDENT}\s*=\s*[^;]+;", "", block).strip():
            return {}
        result = {k: v.strip() for k, v in entries}
        return result if len(result) == len(entries) else {}

    # Parse `default:` branch first.
    def_m = re.search(r"\bdefault\s*:\s*begin\s*(.*?)\s*end", case_body, re.S)
    if not def_m or case_body[def_m.end():].strip():
        return code
    case_arms_text = case_body[: def_m.start()]
    def_assigns = parse_assigns(def_m[1])
    if next_reg not in def_assigns:
        return code
    def_next = def_assigns[next_reg].strip()
    if def_next not in states:
        return code
    out_names = sorted(k for k in def_assigns if k != next_reg)
    if not out_names:
        return code
    def_outs = tuple(def_assigns[k].strip() for k in out_names)
    # Require simple numeric literal defaults (e.g. 0/1/1'b0/1'b1).
    if any(_parse_int(v) is None for v in def_outs):
        return code

    # Parse each state arm: `S: if (inp == 1) begin next_state = X; out = v; ... end else begin ... end`
    # or `S: begin ... end` (Moore/unconditional).
    inp_name: str | None = None
    transitions: dict[str, dict[int, tuple[str, tuple[int, ...]]]] = {}
    arm_pat = re.compile(
        rf"\s*({IDENT})\s*:\s*(?:"
        rf"if\s*\(\s*({IDENT})\s*(?:==\s*(?:1'b1|1))?\s*\)\s*"
        rf"begin\b(.*?)\bend\s*else\s*begin\b(.*?)\bend\b|begin\b(.*?)\bend\b)",
        re.S,
    )

    pos = 0
    while pos < len(case_arms_text):
        am = arm_pat.match(case_arms_text, pos)
        if not am:
            break
        pos = am.end()
        st, sig = am[1], am[2]
        if st not in states or st in transitions:
            return code
        if am[5] is not None:
            # Moore arm: one conditional next state and constant output(s).
            t_map = parse_assigns(am[5])
            choice = re.fullmatch(rf"({IDENT})\s*\?\s*({IDENT})\s*:\s*({IDENT})",
                                  t_map.get(next_reg, ""))
            if not choice:
                return code
            e_map = t_map.copy()
            sig, t_map[next_reg], e_map[next_reg] = choice.groups()
        else:
            t_map, e_map = parse_assigns(am[3]), parse_assigns(am[4])
        if inp_name is None:
            inp_name = sig
        elif inp_name != sig:
            return code
        if set(t_map) != {next_reg, *out_names} or set(e_map) != {next_reg, *out_names}:
            return code
        tn, en = t_map[next_reg], e_map[next_reg]
        if tn not in states or en not in states:
            return code
        t_outs = tuple(_parse_int(t_map[k]) for k in out_names)
        e_outs = tuple(_parse_int(e_map[k]) for k in out_names)
        if any(v is None for v in t_outs + e_outs):
            return code
        transitions[st] = {1: (tn, t_outs), 0: (en, e_outs)}

    if case_arms_text[pos:].strip() or set(transitions) != set(states) or inp_name is None:
        return code

    # Guard: ensure `state_reg`/`next_reg` are not referenced outside the parsed seq/comb blocks,
    # except in their `reg` declaration, and ensure `inp_name` is an input port.
    # Also ensure every output is only assigned in this combinational block.
    stripped = body[: comb_m.start()] + body[comb_m.end() :]
    stripped = stripped.replace(seq_m[0], "")
    for decl in decls:
        stripped = stripped.replace(decl[0], "", 1)
    for lp_m in re.finditer(r"\blocalparam\b(?:\s*\[[^]]+\])?\s*[^;]+;", stripped, re.S):
        stripped = stripped.replace(lp_m[0], "")
    if re.search(rf"\b(?:{re.escape(state_reg)}|{re.escape(next_reg)})\b", stripped):
        return code

    # 5. Iterative partition refinement (Mealy equivalence).
    st_list = sorted(states, key=lambda s: states[s])
    # Initial partition by output vector on (x=0, x=1).
    part: dict[str, int] = {}
    out_sig_to_id: dict[tuple, int] = {}
    for s in st_list:
        sig = (transitions[s][0][1], transitions[s][1][1])
        if sig not in out_sig_to_id:
            out_sig_to_id[sig] = len(out_sig_to_id)
        part[s] = out_sig_to_id[sig]

    while True:
        new_part: dict[str, int] = {}
        sig_to_id: dict[tuple, int] = {}
        for s in st_list:
            sig = (
                part[s],
                part[transitions[s][0][0]],
                part[transitions[s][1][0]],
            )
            if sig not in sig_to_id:
                sig_to_id[sig] = len(sig_to_id)
            new_part[s] = sig_to_id[sig]
        if len(set(new_part.values())) == len(set(part.values())):
            part = new_part
            break
        part = new_part

    # Check if minimization collapsed states; keep canonical block IDs starting with reset block = 0.
    rst_blk = part[rst_state]
    ordered_blks = [rst_blk] + sorted(b for b in set(part.values()) if b != rst_blk)
    if len(ordered_blks) == len(st_list) and msb + 1 <= math.ceil(math.log2(len(st_list))):
        return code
    remap = {old_b: new_b for new_b, old_b in enumerate(ordered_blks)}
    rep_of_blk = {}
    for s in st_list:
        nb = remap[part[s]]
        rep_of_blk.setdefault(nb, s)

    new_k = len(ordered_blks)
    new_w = max(1, math.ceil(math.log2(new_k)))
    new_msb = new_w - 1

    # Also verify unreachable states in original encoding behaved consistently with `default:`:
    # Original `default:` maps to `def_next` (class `remap[part[def_next]]`) with outputs `def_outs`.
    # FormalChecker will verify reachable equivalence (reset -> all cycles).
    def_blk = remap[part[def_next]]
    def_out_vals = tuple(_parse_int(v) for v in def_outs)

    lp_lines = [f"    localparam S{b} = {new_w}'d{b};" for b in range(new_k)]
    # Replace localparam block cleanly (only the first localparam block containing state names).
    lp_full_m = re.search(r"\blocalparam\b(?:\s*\[[^]]+\])?\s*[^;]+;", body, re.S)
    if not lp_full_m:
        return code

    new_arms = []
    for b in range(new_k):
        rep = rep_of_blk[b]
        n1, o1 = transitions[rep][1]
        n0, o0 = transitions[rep][0]
        b1, b0 = remap[part[n1]], remap[part[n0]]
        o1_str = " ".join(f"{nm} = {val};" for nm, val in zip(out_names, o1))
        o0_str = " ".join(f"{nm} = {val};" for nm, val in zip(out_names, o0))
        new_arms.append(
            f"            S{b}: if ({inp_name}) begin {next_reg} = S{b1}; {o1_str} end "
            f"else begin {next_reg} = S{b0}; {o0_str} end"
        )
    def_o_str = " ".join(f"{nm} = {val};" for nm, val in zip(out_names, def_out_vals))
    new_arms.append(f"            default: begin {next_reg} = S{def_blk}; {def_o_str} end")

    new_reg = f"reg [{new_msb}:0] {next_reg}, {state_reg};" if new_msb > 0 else f"reg {next_reg}, {state_reg};"
    new_comb = (
        f"always @(*) begin\n"
        f"        case ({state_reg})\n"
        + "\n".join(new_arms)
        + "\n        endcase\n    end"
    )
    # Apply replacements in reverse offset order? Easier via targeted unique replacements.
    new_body = body.replace(lp_full_m[0], "\n".join(lp_lines), 1)
    for i, decl in enumerate(decls):
        new_body = new_body.replace(decl[0], new_reg if i == 0 else "", 1)
    new_body = new_body.replace(comb_m[0], new_comb, 1)
    # Replace reset state literal inside the sequential block only.
    old_seq = seq_m[0]
    new_seq = re.sub(rf"(?<=\<=)\s*{re.escape(rst_state)}\b", " S0", old_seq)
    if new_seq == old_seq:
        new_seq = old_seq.replace(f"<= {rst_state}", "<= S0")
    new_body = new_body.replace(old_seq, new_seq, 1)

    return code[: mod_m.start()] + new_body + code[mod_m.end() :]


def recode_table(source, top, *, gray=False):
    """Try compact ordinal/Gray codes for state tables with private symbol encodings.

    Only touch a pair of internal state registers and their local constants.
    Leave conditional transitions, output logic, and defaults verbatim.
    """
    code = uncomment(source)
    module = re.search(rf"\bmodule\s+{re.escape(top)}\b.*?\bendmodule\b", code, re.S)
    if not module:
        return code
    body = module[0]
    pair = re.search(rf"\breg\s*\[(\d+)\s*:\s*0\]\s*({IDENT})\s*,\s*({IDENT})\s*;", body)
    if not pair or "fsm_encoding" in body:
        return code
    width = int(pair[1]) + 1
    current, follow = pair[2], pair[3]
    if not re.search(rf"\b{re.escape(current)}\s*<=\s*{re.escape(follow)}\s*;", body):
        current, follow = follow, current
    state, nxt = map(re.escape, (current, follow))
    if not re.search(rf"\b{state}\s*<=\s*{nxt}\s*;", body):
        return code
    blocks = list(re.finditer(r"\blocalparam\b\s*(?:\[[^]]+\]\s*)?([^;]+);", body))
    entries = {}
    for block in blocks:
        for term in block[1].split(","):
            m = re.fullmatch(rf"\s*({IDENT})\s*=\s*(\d+)'([bBdDhH][\da-fA-F_]+)\s*", term)
            if not m or int(m[2]) != width or m[1] in entries:
                return code
            val = _parse_int(f"{m[2]}'{m[3]}")
            if val is None or val.bit_length() > width:
                return code
            entries[m[1]] = val
    n = len(entries)
    if not 3 <= n <= 64 or len(set(entries.values())) != n:
        return code
    # A state must never be exported, indexed or used as numeric datapath data.
    rest = body.replace(pair[0], "", 1)
    rest = re.sub(rf"\bcase\s*\(\s*{state}\s*\)", "", rest)
    rest = re.sub(r"always\s*@\s*\([^)]*\)", "", rest)
    rest = re.sub(rf"\b{state}\s*<=\s*(?:{nxt}|{'|'.join(map(re.escape, entries))})\s*;", "", rest)
    rest = re.sub(rf"\b{nxt}\s*=(?!=)", "", rest)
    if re.search(rf"\b(?:{state}|{nxt})\b", rest):
        return code
    labels = set(re.findall(rf"\b({IDENT})\s*:", body))
    if not set(entries) <= labels:
        return code
    w = (n - 1).bit_length()
    values = [i ^ (i >> 1) if gray else i for i in range(n)]
    declarations = "\n".join(f"localparam [{w-1}:0] {name} = {w}'d{v};"
                              for name, v in zip(entries, values))
    reg = f'(* fsm_encoding = "none" *) reg [{w-1}:0] {current}, {follow};'
    changes = [(pair, reg)] + [(block, declarations if not i else "") for i, block in enumerate(blocks)]
    for match, text in sorted(changes, key=lambda item: item[0].start(), reverse=True):
        body = body[:match.start()] + text + body[match.end():]
    return code[:module.start()] + body + code[module.end():]
