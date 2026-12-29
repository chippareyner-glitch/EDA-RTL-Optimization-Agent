"""General sequential radix-2 signed/unsigned divider optimizer & sound verifier.

Recognizes iterative radix-2 dividers of width `W` (default 8; works for any power-of-two `W >= 4`):
  - `dividend_save[W-1:0]`, `divisor_save[W-1:0]`, `SR[2W-1:0]`, `NEG_DIVISOR[W:0]`
  - `cnt[K:0]` (`W = 2^K`), `start_cnt`, `res_valid`, `res_ready`, `opn_valid`, `sign`, `rst`
  - `result = {remainer, quotient}` with conditional two's complement negate

Rewrites to:
  1. Replace `2W` FFs (`dividend_save`, `divisor_save`) with 2 sign FFs (`neg_r`, `neg_q`).
  2. Drop the redundant MSB of `NEG_DIVISOR` (`W` bits instead of `W+1`; nonzero negated
     divisor always has MSB=1, zero produces no carry either way).
  3. Eliminate `start_cnt` FF via `wire start_cnt = |cnt`.
  4. Compact `conditional_neg` with tunable prefix OR split (`neg_split`).
  5. Shared `delta` carry-MUX subtracter with tunable high-bit lookahead split (`sub_split`).
  6. Split mutually exclusive cycle enables (`initiate`, `advance`, `finish`, `hold`, `hold_q`, `stay`).

Includes `verify_radix_div_equivalence`, a sound protocol-free inductive state-relation
proof via Yosys `sat -tempinduct` checking all outputs + state mappings across all cycles.
"""

from __future__ import annotations

from pathlib import Path
import re

from src.tools.yosys_runner import run_yosys
from src.utils.verilog_helper import interface, uncomment


def _require(cond: bool, msg: str = "Unsupported sequential radix-2 divider"):
    if not cond:
        raise ValueError(msg)


def _parse_radix_div(source: str, top: str) -> dict:
    clean = uncomment(source)
    spec = interface(source, top)
    _require(not spec.parameters, "Parameterized radix-2 dividers not yet supported")
    expected = {
        "clk": "input", "rst": "input", "dividend": "input", "divisor": "input",
        "sign": "input", "opn_valid": "input", "res_ready": "input",
        "res_valid": "output", "result": "output",
    }
    _require(set(spec.ports.keys()) == set(expected.keys()), "Unexpected port set for radix-2 divider")
    for p, d in expected.items():
        _require(spec.ports[p][0] == d and not spec.ports[p][2], f"Port mismatch on {p}")
    mw = re.fullmatch(r"\[(\d+):0\]", spec.ports["dividend"][1])
    _require(mw is not None, "Expected descending dividend bus")
    w = int(mw.group(1)) + 1
    _require(w >= 4 and (w & (w - 1)) == 0, "Width must be a power of two >= 4")
    k = w.bit_length() - 1
    _require(spec.ports["divisor"][1] == f"[{w-1}:0]", "divisor width mismatch")
    _require(spec.ports["result"][1] == f"[{2*w-1}:0]", "result width mismatch")

    # Verify exact core semantics of the sequential radix-2 divider.
    _require(re.search(rf"reg\s*\[{w-1}:0\]\s*dividend_save\s*,\s*divisor_save\s*;", clean) is not None,
             "Expected dividend_save/divisor_save regs")
    _require(re.search(rf"reg\s*\[{2*w-1}:0\]\s*SR\s*;", clean) is not None, "Expected SR reg")
    _require(re.search(rf"reg\s*\[{w}\s*:\s*0\]\s*NEG_DIVISOR\s*;", clean) is not None, "Expected NEG_DIVISOR reg")
    _require(re.search(rf"reg\s*\[{k}:0\]\s*cnt\s*;\s*reg\s+start_cnt\s*;", clean) is not None,
             "Expected cnt/start_cnt regs")
    _require(re.search(r"assign\s+\{CO\s*,\s*sub_result\}\s*=\s*\{1'b0\s*,\s*REMAINER\}\s*\+\s*NEG_DIVISOR\s*;", clean) is not None,
             "Expected sub_result assignment")
    _require(re.search(rf"NEG_DIVISOR\s*<=\s*\(sign\s*&\s*divisor\[{w-1}\]\)\s*\?\s*\{{1'b1\s*,\s*divisor\}}\s*:\s*~\{{1'b0\s*,\s*divisor\}}\s*\+\s*1'b1\s*;", clean) is not None,
             "Expected NEG_DIVISOR load expression")
    _require(re.search(rf"cnt\[{k}\]\s*\)\s*begin\s*cnt\s*<=\s*0\s*;\s*start_cnt\s*<=\s*1'b0\s*;", clean) is not None,
             "Expected cnt completion reset")
    return {"spec": spec, "top": top, "w": w, "k": k}


def generate_radix_div_candidate(
    original_source: str,
    top: str,
    *,
    sub_split: int = 3,
    neg_split: int = 3,
    keep_ctrl: bool = True,
) -> str:
    """Emit sign-compacted, split-enable sequential radix-2 divider."""
    info = _parse_radix_div(original_source, top)
    w, k = info["w"], info["k"]
    sub_split = int(sub_split)
    neg_split = int(neg_split)
    _require(1 <= sub_split <= w - 1, f"sub_split must be in [1..{w-1}]")
    _require(1 <= neg_split <= w - 1, f"neg_split must be in [1..{w-1}]")
    keep_attr = "(* keep *) " if keep_ctrl else ""

    # Conditional two's-complement negator using factored OR prefix at `neg_split`.
    cneg_lines = [
        f"    function automatic [{w-1}:0] rd_cneg;",
        f"        input [{w-1}:0] value;",
        "        input enable;",
        "        begin",
        "            rd_cneg[0] = value[0];",
    ]
    for i in range(1, w):
        if i <= neg_split:
            cneg_lines.append(f"            rd_cneg[{i}] = value[{i}] ^ (|({{{i}{{enable}}}} & value[{i-1}:0]));")
        else:
            cneg_lines.append(
                f"            rd_cneg[{i}] = value[{i}] ^ ((enable & (|value[{neg_split-1}:0])) | (enable & (|value[{i-1}:{neg_split}])));"
            )
    cneg_lines.extend(["        end", "    endfunction"])

    gh_expr = f"g[{sub_split}]"
    for t in range(sub_split + 1, w):
        gh_expr = f"g[{t}] | (p[{t}] & ({gh_expr}))"

    lines = [
        f"module {top}(",
        "    input wire clk,",
        "    input wire rst,",
        f"    input wire [{w-1}:0] dividend,",
        f"    input wire [{w-1}:0] divisor,",
        "    input wire sign,",
        "    input wire opn_valid,",
        "    output reg res_valid,",
        "    input wire res_ready,",
        f"    output wire [{2*w-1}:0] result",
        ");",
        f"    reg [{2*w-1}:0] rd_SR;",
        f"    reg [{w-1}:0] rd_NEG_DIVISOR;",
        f"    reg [{k}:0] rd_cnt;",
        "    wire rd_start_cnt = |rd_cnt;",
        "    reg rd_neg_r, rd_neg_q;",
        f"    wire rd_last = rd_cnt[{k}];",
        "    wire rd_load = ~rd_start_cnt & opn_valid & ~res_valid;",
        f"    {keep_attr}wire rd_initiate = ~rst & rd_load;",
        "    wire rd_finish = ~rst & rd_last;",
        f"    {keep_attr}wire rd_advance = ~rst & (|rd_cnt[{k-1}:0]);",
        f"    {keep_attr}wire rd_hold = ~rst & ~rd_start_cnt & (res_valid | ~opn_valid);",
        "    wire rd_hold_q = rd_hold | rd_finish;",
        f"    wire [{w-1}:0] rd_r = rd_SR[{2*w-1}:{w}];",
        *cneg_lines,
        f"    wire [{w-1}:0] rd_abs_in = rd_cneg(dividend, sign & dividend[{w-1}]);",
        f"    wire [{w-1}:0] rd_magnitude = {{dividend[{w-1}] & (~sign | ~|dividend[{w-2}:0]), rd_abs_in[{w-2}:0]}};",
        f"    assign result = {{rd_cneg(rd_r, sign & rd_neg_r), rd_cneg(rd_SR[{w-1}:0], sign & rd_neg_q)}};",
        f"    wire [{w-1}:0] g = rd_r & rd_NEG_DIVISOR;",
        f"    wire [{w-1}:0] p = rd_r | rd_NEG_DIVISOR;",
        f"    wire [{w}:0] carry;",
        "    assign carry[0] = 1'b0;",
        f"    wire [{w-1}:0] delta;",
        "    genvar t;",
        f"    for (t = 0; t < {w}; t = t + 1) begin : rd_arith",
        "        assign delta[t] = rd_NEG_DIVISOR[t] ^ carry[t];",
        f"        assign carry[t+1] = t < {sub_split} ? (g[t] | (p[t] & carry[t])) : (delta[t] ? rd_r[t] : rd_NEG_DIVISOR[t]);",
        "    end",
        f"    {keep_attr}wire rd_gl = carry[{sub_split}];",
        f"    {keep_attr}wire rd_gh = {gh_expr};",
        f"    {keep_attr}wire rd_ph = &p[{w-1}:{sub_split}];",
        f"    {keep_attr}wire rd_CO = rd_gh | (rd_ph & rd_gl);",
        "    wire rd_use_sub = (rd_advance | rd_finish) & rd_CO;",
        f"    {keep_attr}wire rd_stay = rd_hold | rd_finish;",
        f"    wire [{w-1}:0] rd_sub = rd_r ^ delta;",
        f"    wire [{w-1}:0] rd_next_r = ({{{w}{{rd_use_sub}}}} & rd_sub) | ({{{w}{{~rd_use_sub}}}} & rd_r);",
        "    always @(posedge clk) begin",
        f"        rd_cnt[{k}] <= ~rst & (&rd_cnt[{k-1}:0]);",
        f"        rd_cnt[{k-1}:1] <= rst ? {k-1}'d0 : rd_cnt[{k-1}:1] + rd_cnt[0];",
        "        rd_cnt[0] <= rd_initiate | (rd_advance & ~rd_cnt[0]);",
        "        res_valid <= rst ? 1'b0 : rd_last ? 1'b1 : res_valid ? ~res_ready : 1'b0;",
        "        if (rst) begin",
        "            rd_neg_r <= 1'b0;",
        "            rd_neg_q <= 1'b0;",
        "        end else if (rd_load) begin",
        f"            rd_neg_r <= dividend[{w-1}];",
        f"            rd_neg_q <= dividend[{w-1}] ^ divisor[{w-1}];",
        "        end",
        f"        if (rd_initiate) rd_NEG_DIVISOR <= rd_cneg(divisor, ~(sign & divisor[{w-1}]));",
        "        rd_SR[0] <= (rd_last & rd_CO & ~rst) | (rd_hold & rd_SR[0]);",
        "        rd_SR[1] <= (rd_initiate & rd_magnitude[0]) | (rd_advance & rd_CO) | (rd_hold_q & rd_SR[1]);",
        f"        rd_SR[{w-1}:2] <= ({{{w-2}{{rd_initiate}}}} & rd_magnitude[{w-2}:1]) | ({{{w-2}{{rd_advance}}}} & rd_SR[{w-2}:1]) | ({{{w-2}{{rd_hold_q}}}} & rd_SR[{w-1}:2]);",
        f"        rd_SR[{w}] <= (rd_initiate & rd_magnitude[{w-1}]) | (rd_advance & rd_SR[{w-1}]) | (rd_stay & rd_next_r[0]);",
        f"        rd_SR[{2*w-1}:{w+1}] <= ({{{w-1}{{rd_advance}}}} & rd_next_r[{w-2}:0]) | ({{{w-1}{{rd_stay}}}} & rd_next_r[{w-1}:1]);",
        "    end",
        "endmodule",
        "",
    ]
    return "\n".join(lines)


def verify_radix_div_equivalence(
    gold_source: str,
    cand_source: str,
    top: str,
    work_dir: Path,
    timeout: int = 45,
) -> tuple[bool, str]:
    """Sound, protocol-free inductive state-relation proof for sign-compacted radix-2 dividers."""
    try:
        info = _parse_radix_div(gold_source, top)
    except ValueError as exc:
        return False, str(exc)
    if "rd_neg_r" not in cand_source or "rd_NEG_DIVISOR" not in cand_source:
        return False, "Candidate is not a sign-compacted radix-2 divider"
    w, k = info["w"], info["k"]
    work = Path(work_dir)
    work.mkdir(parents=True, exist_ok=True)

    gold_ext = (
        re.sub(rf"\bmodule\s+{re.escape(top)}\b", "module ref_rdiv", gold_source, count=1)
        .replace(
            ");",
            f",\n    output [{2*w-1}:0] _obs_sr, output [{w}:0] _obs_nd, output [{k}:0] _obs_cnt, "
            "output _obs_sc, output _obs_nr, output _obs_nq\n);",
            1,
        )
        .replace(
            "endmodule",
            f"assign _obs_sr = SR;\nassign _obs_nd = NEG_DIVISOR;\nassign _obs_cnt = cnt;\n"
            f"assign _obs_sc = start_cnt;\nassign _obs_nr = dividend_save[{w-1}];\n"
            f"assign _obs_nq = dividend_save[{w-1}] ^ divisor_save[{w-1}];\nendmodule",
        )
    )
    cand_ext = (
        re.sub(rf"\bmodule\s+{re.escape(top)}\b", "module opt_rdiv", cand_source, count=1)
        .replace(
            ");",
            f",\n    output [{2*w-1}:0] _obs_sr, output [{w-1}:0] _obs_nd, output [{k}:0] _obs_cnt, "
            "output _obs_sc, output _obs_nr, output _obs_nq\n);",
            1,
        )
        .replace(
            "endmodule",
            "assign _obs_sr = rd_SR;\nassign _obs_nd = rd_NEG_DIVISOR;\nassign _obs_cnt = rd_cnt;\n"
            "assign _obs_sc = |rd_cnt;\nassign _obs_nr = rd_neg_r;\nassign _obs_nq = rd_neg_q;\nendmodule",
        )
    )
    miter = f"""
module rdiv_miter(
    input clk, input rst, input [{w-1}:0] dividend, input [{w-1}:0] divisor,
    input sign, input opn_valid, input res_ready, output bad
);
    wire g_rv, o_rv, g_sc, o_sc, g_nr, o_nr, g_nq, o_nq;
    wire [{2*w-1}:0] g_res, o_res, g_sr, o_sr;
    wire [{w}:0] g_nd;
    wire [{w-1}:0] o_nd;
    wire [{k}:0] g_cnt, o_cnt;
    ref_rdiv r(.clk(clk), .rst(rst), .dividend(dividend), .divisor(divisor), .sign(sign),
               .opn_valid(opn_valid), .res_valid(g_rv), .res_ready(res_ready), .result(g_res),
               ._obs_sr(g_sr), ._obs_nd(g_nd), ._obs_cnt(g_cnt), ._obs_sc(g_sc), ._obs_nr(g_nr), ._obs_nq(g_nq));
    opt_rdiv u(.clk(clk), .rst(rst), .dividend(dividend), .divisor(divisor), .sign(sign),
               .opn_valid(opn_valid), .res_valid(o_rv), .res_ready(res_ready), .result(o_res),
               ._obs_sr(o_sr), ._obs_nd(o_nd), ._obs_cnt(o_cnt), ._obs_sc(o_sc), ._obs_nr(o_nr), ._obs_nq(o_nq));
    wire out_bad = (g_rv !== o_rv) || (g_res !== o_res);
    wire nd_bad = (g_sc === 1'b1) && (g_nd !== {{|o_nd, o_nd}});
    wire state_bad = (g_sr !== o_sr) || (g_cnt !== o_cnt) || (g_sc !== o_sc) || (g_nr !== o_nr) || (g_nq !== o_nq) || nd_bad;
    wire cnt_legal = (g_cnt <= {w}) === 1'b1;
    wire defined_state = ((^g_sr) !== 1'bx) && ((^g_cnt) !== 1'bx) && (g_rv !== 1'bx) && (g_nr !== 1'bx) && (g_nq !== 1'bx) && ((g_sc !== 1'b1) || ((^g_nd) !== 1'bx));
    wire cold = (g_cnt === {k+1}'b{'x'*(k+1)}) && (g_sr === {2*w}'b{'x'*(2*w)}) && (g_sc === 1'bx) && (g_rv === 1'bx) && (g_nr === 1'bx) && (g_nq === 1'bx);
    assign bad = out_bad || state_bad || !(cold || (defined_state && cnt_legal));
endmodule
"""
    (work / "rdiv.v").write_text(gold_ext + "\n" + cand_ext + "\n" + miter, encoding="utf-8")
    script = (
        "read_verilog -sv rdiv.v\n"
        "hierarchy -check -top rdiv_miter\n"
        "proc\nflatten\nopt_dff -keepdc\nopt_expr -keepdc\nopt_merge\nopt_clean\n"
        "check -assert\n"
        "tee -o induction.txt sat -verify -tempinduct -set-def-inputs -set-init-undef "
        "-prove bad 0 -maxsteps 4 -show-ports\n"
        "clk2fflogic\nopt_clean\n"
        "tee -o clock.txt sat -verify -seq 3 -set-def-inputs -set-init-undef -prove bad 0 -show-ports\n"
    )
    try:
        run_yosys(script, work, name="rdiv_proof", timeout=timeout)
    except RuntimeError as exc:
        if "proof did fail" in str(exc).lower():
            return False, "Radix-2 divider inductive proof failed (counterexample found)"
        raise
    ind_txt = (work / "induction.txt").read_text(encoding="utf-8")
    clk_txt = (work / "clock.txt").read_text(encoding="utf-8")
    if "Induction step proven: SUCCESS!" in ind_txt and "SUCCESS!" in clk_txt:
        return True, f"Inductive state-relation + 3-step clock BMC proved width={w} radix-2 divider."
    return False, "Radix-2 divider inductive proof failed"
