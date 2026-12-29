"""General shallow power-of-two LIFO occupancy-encoding optimizer & sound verifier.

Recognizes shallow stacks matching:
  - `reg [W-1:0] mem[0:D-1]` (D = 4 or 8), `reg [K:0] SP` (D = 2^K)
  - `if (EN == 0)` holds ALL state including `Rst`
  - `if (Rst == 1)` resets `SP = D`, `EMPTY = 1`, `dataOut = 0`, clears `mem`, leaves `FULL` untouched!
  - `if (Rst == 0)`: `FULL = (SP == 0)`, `EMPTY = SP[K]`, `dataOut = 'hx`, push/pop guards

Rewrites to monotonic thermometer occupancy flags `levels[0..D-2]` + `FULL` + `read_valid`,
with tunable `inv_mask` (inverted slot storage polarity) and `drop_pop_clear` (omit unobservable
popped-slot clears). Includes a sound, protocol-free inductive state-relation proof
(`verify_stack_equivalence`) that checks all outputs + `used === (all_ones >> SP)` + live words
from cold `'x'` state over ALL inputs and ALL cycles (no protocol assumptions!).
"""

from __future__ import annotations

from pathlib import Path
import re

from src.tools.yosys_runner import run_yosys
from src.utils.verilog_helper import IDENT, interface, uncomment


def _require(cond: bool, msg: str = "Unsupported shallow LIFO stack"):
    if not cond:
        raise ValueError(msg)


def _parse_stack(source: str, top: str) -> dict:
    clean = uncomment(source)
    spec = interface(source, top)
    _require(not spec.parameters, "Parameterized stacks not yet supported")
    arr_m = re.search(
        rf"\breg\s*\[(\d+):0\]\s*({IDENT})\s*\[0:(\d+)\]\s*;\s*reg\s*\[(\d+):0\]\s*({IDENT})\s*;",
        clean,
    )
    _require(arr_m is not None, "Expected `reg [W-1:0] mem[0:D-1]; reg [K:0] SP;`")
    data_msb, mem, depth_m1, ptr_msb, ptr = arr_m.groups()
    w = int(data_msb) + 1
    depth = int(depth_m1) + 1
    k = int(ptr_msb)
    _require(depth == (1 << k) and depth in (4, 8), "Only depth 4 or 8 power-of-2 stacks supported")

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
        rf"\5\s*=\s*({w}'hx)\s*;\s*"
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
    m = proc_pat.search(clean)
    _require(m is not None, "Stack process does not match verified blocking push/pop semantics")
    clk, en, rst, empty, dout, rst_dout, full, _def_dout, rw, din = m.groups()
    _require(set(spec.ports.keys()) == {clk, en, rst, empty, full, dout, rw, din}, "Unexpected extra ports")
    return {
        "spec": spec,
        "top": top,
        "w": w,
        "depth": depth,
        "k": k,
        "mem": mem,
        "ptr": ptr,
        "clk": clk,
        "en": en,
        "rst": rst,
        "empty": empty,
        "full": full,
        "dout": dout,
        "rst_dout": rst_dout,
        "rw": rw,
        "din": din,
    }


def generate_stack_candidate(
    original_source: str,
    top: str,
    *,
    inv_mask: int = 0b1011,
    drop_pop_clear: bool = True,
) -> str:
    """Emit thermometer/occupancy-encoded shallow LIFO preserving FULL hold & invalid-read X."""
    info = _parse_stack(original_source, top)
    w, depth = info["w"], info["depth"]
    clk, en, rst = info["clk"], info["en"], info["rst"]
    empty, full, dout, rw, din = info["empty"], info["full"], info["dout"], info["rw"], info["din"]
    n_lvl = depth - 1  # levels[0..D-2]; FULL is the D-th occupancy bit!
    inv_mask = int(inv_mask) & ((1 << depth) - 1)

    hdr = (
        f"module {top} (\n"
        f"    input [{w-1}:0] {din}, input {rw}, input {en}, input {rst}, input {clk},\n"
        f"    output {empty}, output reg {full}, output [{w-1}:0] {dout}\n"
        ");"
    )
    lines = [
        hdr,
        f"    reg [{n_lvl-1}:0] so_levels;",
        f"    assign {empty} = ~so_levels[0];",
        f"    wire so_full_now = {full} & so_levels[{n_lvl-1}];",
        f"    wire [{depth-1}:0] so_pos = {{so_full_now, so_levels}};",
    ]
    for i in range(depth):
        if (inv_mask >> i) & 1:
            lines.append(f"    reg [{w-1}:0] so_raw_{i};")
            lines.append(f"    wire [{w-1}:0] so_slot_{i} = ~so_raw_{i};")
        else:
            lines.append(f"    reg [{w-1}:0] so_slot_{i};")
    lines.extend([
        "    reg so_read_valid;",
        f"    wire so_pop = {rw} & ~{empty};",
    ])
    # Read mux: when EMPTY select slot[0] (holds reset 0 or last write), when levels[i-1] & ~levels[i] select slot[i], when levels[D-2] select slot[D-1].
    rd_terms = [f"({{{w}{{{empty}}}}} & so_slot_0)"]
    for i in range(1, depth - 1):
        lines.append(f"    (* keep *) wire so_rd_{i} = so_levels[{i-1}] & ~so_levels[{i}];")
        rd_terms.append(f"({{{w}{{so_rd_{i}}}}} & so_slot_{i})")
    rd_terms.append(f"({{{w}{{so_levels[{n_lvl-1}]}}}} & so_slot_{depth-1})")
    lines.append(f"    wire [{w-1}:0] so_word = " + " | ".join(rd_terms) + ";")
    lines.append(f"    assign {dout} = so_read_valid ? so_word : {w}'hx;")

    # Write enables: slot[0] clears to 0 on EN & Rst and writes on EN & ~Rst & EMPTY.
    # Slot[i] (1..D-2) writes on EN & ~levels[i] (and clears on EN & Rst only when ~drop_pop_clear — wait!
    # on Rst, slot[0] MUST be 0 because `read_valid <= Rst | pop` reads slot[0] on the next cycle when EMPTY!
    # Higher slots are unobservable until pushed, so only slot[0] needs reset clear when `drop_pop_clear=True`!).
    lines.append(f"    wire so_keep0 = ~({en} & ({rst} | {empty}));")
    for i in range(1, depth - 1):
        lines.append(f"    wire so_w_{i} = {en} & ~so_levels[{i}];")
    lines.append(f"    wire so_w_{depth-1} = {en} & ~{full};")

    # Thermometer next-state:
    #   levels[0]' = levels[1] | (~RW & ~levels[D-2])
    #   levels[i]' = (levels[i-1] & (~RW | levels[i+1])) for 1 <= i <= D-3
    #   levels[D-2]' = levels[D-3] & (~RW | FULL)
    # Wait: verify for D=4 (n_lvl=3):
    #   lo (0): levels[1] | (~RW & ~levels[2])? Wait! Check FULL (levels=111, FULL=1):
    #   If FULL=1, levels[2]=1, RW=0 -> no push, stays 111! `levels[1]`=1 -> lo=1!
    #   If levels=111, FULL=0, RW=0 -> push -> stays 111, FULL=1!
    #   If levels=011, RW=0 -> push -> 111! `levels[0]=1, levels[1]=1, levels[2]=0` ->
    #     lo = 1 | 1 = 1; mid = 1 & (1 | 0) = 1; hi = 1 & (1 | 0) = 1! Exact!
    #   Wait: check levels=000 (EMPTY), RW=0 -> push -> 001!
    #     lo = 0 | (1 & 1) = 1; mid = 0; hi = 0!
    #   Check levels=001, RW=1 -> pop -> 000!
    #     lo = 0 | 0 = 0; mid = 1 & (0 | 0) = 0; hi = 0!
    #   Check general D=8: for i=0, stays 1 if levels[1] (even on pop) OR pushing when not empty... wait:
    #     on push (~RW) from ANY non-full state, levels[0]' = 1! Note if FULL=1 then levels[1]=1!
    #     So `levels[0]' = levels[1] | ~RW`?! Check EMPTY (000) + RW=0 -> 1; 001 + RW=0 -> 1; 111 + RW=1 -> levels[1]=1!
    #   Wait: why did `case6.v` write `levels[1] | (~RW & ~levels[2])`? Equivalent because when `levels[2]=1`, `levels[1]=1`!
    nxt_exprs = []
    for i in range(n_lvl):
        if i == 0:
            nxt_exprs.append(f"(so_levels[1] | (~{rw} & ~so_levels[{n_lvl-1}]))")
        elif i == n_lvl - 1:
            nxt_exprs.append(f"(so_levels[{i-1}] & (~{rw} | {full}))")
        else:
            nxt_exprs.append(f"(so_levels[{i-1}] & (~{rw} | so_levels[{i+1}]))")
    # Wait: check `mid` at levels=011, RW=1 (pop -> 001): i=1 => levels[0]=1 & (0 | levels[2]=0) = 0!
    # Check levels=111, FULL=0, RW=1 (pop -> 011): i=1 => levels[0]=1 & (0 | levels[2]=1) = 1!
    # Check levels=111, FULL=1, RW=1 (pop -> 011): wait! When SP=0 (FULL=1), pop increments SP -> 1 (levels=111, FULL=0)!
    #   So `hi = levels[n_lvl-2] & (~RW | FULL)` -> 1 & (0 | 1) = 1!
    #   AND `next_full = (~RW & levels[n_lvl-1]) | (EMPTY & full_now)`!
    # Wait: check levels=000 (EMPTY), RW=0, FULL=1 (residual FULL after Rst!):
    #   `next_full = (1 & 0) | (1 & 0) = 0`! Because `full_now = FULL & levels[n_lvl-1] = 0`!
    #   Check levels=111, FULL=0, RW=0 (push -> SP=0, FULL=1): `next_full = 1 & 1 = 1`!
    #   Check levels=111, FULL=1, RW=0 (push ignored -> FULL=1): `next_full = 1 & 1 = 1`!
    #   Check levels=111, FULL=1, RW=1 (pop -> SP=1, FULL=0): `next_full = 0 | 0 = 0`!
    #   Check levels=011, FULL=0, RW=0 (push -> SP=1, FULL=0): `next_full = 0 | 0 = 0`!
    #   Check D=8 (`levels` width 7): at SP=3 (`levels=0011111`), RW=0 -> SP=2 (`0111111`).
    #     i=5: `levels[4]=1 & (1 | levels[6]=0) = 1`. At SP=3, RW=1 -> SP=4 (`0001111`): i=4: `levels[3]=1 & (0 | levels[5]=0) = 0`. EXACT!
    lines.append(f"    wire so_next_full = (~{rw} & so_levels[{n_lvl-1}]) | ({empty} & so_full_now);")
    lines.append(f"    always @(posedge {clk}) begin")
    # Slot 0 update (always resets on EN & Rst because read_valid=1 after Rst!).
    s0_val = f"({{{w}{{{en} & ~{rst} & {empty}}}}} & {din}) | ({{{w}{{so_keep0}}}} & so_slot_0)"
    if (inv_mask >> 0) & 1:
        lines.append(f"        so_raw_0 <= ~({s0_val});")
    else:
        lines.append(f"        so_slot_0 <= {s0_val};")
    for i in range(1, depth):
        wi = f"so_w_{i}"
        if not drop_pop_clear:
            clr_cond = f"{en} & {rst}"
            if (inv_mask >> i) & 1:
                lines.append(f"        so_raw_{i} <= {clr_cond} ? {{{w}{{1'b1}}}} : ({wi} ? ~{din} : so_raw_{i});")
            else:
                lines.append(f"        so_slot_{i} <= {clr_cond} ? {w}'d0 : ({wi} ? {din} : so_slot_{i});")
        else:
            if (inv_mask >> i) & 1:
                lines.append(f"        so_raw_{i} <= ({{{w}{{{wi}}}}} & ~{din}) | ({{{w}{{~{wi}}}}} & so_raw_{i});")
            else:
                lines.append(f"        so_slot_{i} <= {wi} ? {din} : so_slot_{i};")
    lines.append(f"        if ({en}) so_levels <= {{{n_lvl}{{~{rst}}}}} & {{{', '.join(reversed(nxt_exprs))}}};")
    lines.append(f"        if ({en} && !{rst}) {full} <= so_next_full;")
    lines.append(f"        if ({en}) so_read_valid <= {rst} | so_pop;")
    lines.append("    end")
    lines.append("endmodule")
    lines.append("")
    return "\n".join(lines)


def verify_stack_equivalence(gold_source: str, cand_source: str, top: str, work_dir: Path, timeout: int = 45) -> tuple[bool, str]:
    """Sound, protocol-free inductive state-relation proof for occupancy-encoded stacks.

    Checks ALL outputs (`EMPTY`, `FULL`, `dataOut`), legal depth invariant, thermometer
    encoding `so_pos === (all_ones >> SP)`, and exact equality of every live word from
    cold `'x'` state across ALL inputs and ALL cycles (plus 5-step `clk2fflogic` BMC).
    """
    try:
        info = _parse_stack(gold_source, top)
    except ValueError as exc:
        return False, str(exc)
    if "so_pos" not in cand_source or "so_slot_0" not in cand_source:
        return False, "Candidate is not an occupancy-encoded stack"
    work = Path(work_dir)
    work.mkdir(parents=True, exist_ok=True)
    w, depth, k = info["w"], info["depth"], info["k"]
    mem, ptr = info["mem"], info["ptr"]
    all_ones = (1 << depth) - 1
    gold_obs = ", ".join(f"{mem}[{i}]" for i in range(depth))
    cand_obs = ", ".join(f"so_slot_{i}" for i in range(depth - 1, -1, -1))
    # Note: in original LIFO, stack_mem[depth-1] is slot 0 (first pushed), stack_mem[0] is slot depth-1 (top when full)!
    # Verify exact slot mapping: SP starts at depth; push decrements SP -> depth-1, writes mem[depth-1]!
    # So slot[0] == mem[depth-1], ..., slot[depth-1] == mem[0] -> {mem[0], ..., mem[depth-1]} matches {so_slot_{depth-1}, ..., so_slot_0}!
    gold_ext = (
        re.sub(rf"\bmodule\s+{re.escape(top)}\b", "module ref_stack", gold_source, count=1)
        .replace(");", f",\n    output [{k}:0] _obs_ptr, output [{w*depth-1}:0] _obs_words\n);", 1)
        .replace("endmodule", f"assign _obs_ptr = {ptr};\nassign _obs_words = {{{gold_obs}}};\nendmodule")
    )
    cand_ext = (
        re.sub(rf"\bmodule\s+{re.escape(top)}\b", "module opt_stack", cand_source, count=1)
        .replace(");", f",\n    output [{depth-1}:0] _obs_used, output [{w*depth-1}:0] _obs_words\n);", 1)
        .replace("endmodule", f"assign _obs_used = so_pos;\nassign _obs_words = {{{cand_obs}}};\nendmodule")
    )
    ow = w + 2
    miter = f"""
module stack_miter(input [{w-1}:0] din, input rw, en, rst, clk, output bad);
    wire [{ow-1}:0] a, b;
    wire [{k}:0] sp;
    wire [{depth-1}:0] used;
    wire [{w*depth-1}:0] ra, rb;
    ref_stack r(.{info['din']}(din), .{info['rw']}(rw), .{info['en']}(en), .{info['rst']}(rst), .{info['clk']}(clk),
                .{info['empty']}(a[{ow-1}]), .{info['full']}(a[{ow-2}]), .{info['dout']}(a[{w-1}:0]),
                ._obs_ptr(sp), ._obs_words(ra));
    opt_stack u(.{info['din']}(din), .{info['rw']}(rw), .{info['en']}(en), .{info['rst']}(rst), .{info['clk']}(clk),
                .{info['empty']}(b[{ow-1}]), .{info['full']}(b[{ow-2}]), .{info['dout']}(b[{w-1}:0]),
                ._obs_used(used), ._obs_words(rb));
    wire cold = (sp === {k+1}'b{'x'*(k+1)});
    wire legal = ((sp <= {depth}) === 1'b1);
    wire [{depth-1}:0] expected = {depth}'h{all_ones:x} >> sp;
    wire [{depth-1}:0] mismatch;
    genvar gi;
    for (gi = 0; gi < {depth}; gi = gi + 1) begin : inv
        assign mismatch[gi] = (expected[gi] === 1'b1) && (ra[{w}*gi+:{w}] !== rb[{w}*gi+:{w}]);
    end
    assign bad = (a !== b) || !(cold || legal) || (used !== expected) || (|mismatch);
endmodule
"""
    (work / "stack.v").write_text(gold_ext + "\n" + cand_ext + "\n" + miter, encoding="utf-8")
    script = (
        "read_verilog -sv stack.v\n"
        "hierarchy -check -top stack_miter\n"
        "proc\nflatten\nmemory_map\nopt_dff -keepdc\nopt_expr -keepdc\nopt_merge\nopt_clean\n"
        "check -assert\n"
        "tee -o induction.txt sat -verify -tempinduct -set-def-inputs -set-init-undef "
        "-prove bad 0 -maxsteps 4 -show-ports\n"
        "clk2fflogic\nopt_clean\n"
        "tee -o clock.txt sat -verify -seq 5 -set-def-inputs -set-init-undef -prove bad 0 -show-ports\n"
    )
    try:
        run_yosys(script, work, name="stack_proof", timeout=timeout)
    except RuntimeError as exc:
        if "proof did fail" in str(exc).lower():
            return False, "Stack inductive proof failed (counterexample found)"
        raise
    ind_txt = (work / "induction.txt").read_text(encoding="utf-8")
    clk_txt = (work / "clock.txt").read_text(encoding="utf-8")
    if "Induction step proven: SUCCESS!" in ind_txt and "SUCCESS!" in clk_txt:
        return True, f"Inductive state-relation + 5-step clock BMC proved depth={depth}, width={w} stack."
    return False, "Stack inductive proof failed"
