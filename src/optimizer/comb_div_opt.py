"""General combinational unsigned restoring divider optimizer (design-independent).

Recognizes unrolled shift-subtract restoring dividers of arbitrary `(W_A, W_B)`:
  - `A[W_A-1:0]`, `B[W_B-1:0]`, `result[W_A-1:0]`, `odd[W_A-1:0]`
  - Divide-by-zero returns `{result, odd} = {0, 0}`
  - Each quotient bit stage uses strict `B < cand_k` (`cand_k > B`) subtraction

Rewrites each stage to:
  1. Shared `bn = ~B` across all stages.
  2. Carry-MUX subtracter `delta[i] = bn[i] ^ c[i]; c[i+1] = delta[i] ? x[i] : bn[i]`
     so `delta` doubles as the select input for the next carry!
  3. Parallel strict unsigned comparator on low bits `[0..split-1]` combined with a
     high-bit carry-lookahead `(gh, ph)` for `take = prev_msb | gh | (ph & low)`.
  4. Conditional subtract via XOR: `rem_k = x ^ ({W_B{take}} & delta)`.
"""

from __future__ import annotations

import re

from src.utils.verilog_helper import interface, uncomment


def _require(cond: bool, msg: str = "Unsupported combinational restoring divider"):
    if not cond:
        raise ValueError(msg)


def _parse_comb_div(source: str, top: str) -> dict:
    clean = uncomment(source)
    spec = interface(source, top)
    _require(not spec.parameters, "Parameterized combinational dividers not yet supported")
    _require(not re.search(r"\balways\b", clean), "Expected purely combinational divider")
    in_ports = [(n, s) for n, (d, s, dm) in spec.ports.items() if d == "input" and not dm]
    out_ports = [(n, s) for n, (d, s, dm) in spec.ports.items() if d == "output" and not dm]
    _require(len(in_ports) == 2 and len(out_ports) == 2, "Expected 2 inputs (A, B) and 2 outputs (result, odd)")
    _require({n for n, _ in in_ports} == {"A", "B"} and {n for n, _ in out_ports} == {"result", "odd"},
             "Expected ports A, B, result, odd")
    ma = re.fullmatch(r"\[(\d+):0\]", spec.ports["A"][1])
    mb = re.fullmatch(r"\[(\d+):0\]", spec.ports["B"][1])
    mr = re.fullmatch(r"\[(\d+):0\]", spec.ports["result"][1])
    mo = re.fullmatch(r"\[(\d+):0\]", spec.ports["odd"][1])
    _require(all(m is not None for m in (ma, mb, mr, mo)), "Expected descending bus ports")
    wa = int(ma.group(1)) + 1
    wb = int(mb.group(1)) + 1
    wr = int(mr.group(1)) + 1
    wo = int(mo.group(1)) + 1
    _require(wr == wa and wo == wa and wa >= wb and wb >= 3, "Unsupported divider widths")
    n_stages = wa - wb + 1
    # Verify exact restoring divider structure and divide-by-zero behavior.
    _require(re.search(r"assign\s+b_nonzero\s*=\s*\(\s*\(?b_reg\)?\s*!=\s*\(\d+'d0\)\s*\)\s*;", clean) is not None,
             "Expected b_nonzero guard")
    _require(re.search(r"assign\s+result\s*=\s*\(\s*\(?b_nonzero\)?\s*\?", clean) is not None,
             "Expected b_nonzero mux on result")
    _require(re.search(r"assign\s+odd\s*=\s*\(\s*\(?b_nonzero\)?\s*\?", clean) is not None,
             "Expected b_nonzero mux on odd")
    _require(re.search(rf"assign\s+initial_remainder\s*=\s*a_reg\[{wa-1}:{wa-wb}\]\s*;", clean) is not None,
             "Expected initial_remainder = a_reg[wa-1:wa-wb]")
    _require(re.search(r"b_reg\s*\)\s*<\s*\(\s*initial_remainder", clean) is not None,
             "Expected strict restoring compare b_reg < initial_remainder")
    for k in range(n_stages - 1):
        _require(re.search(rf"assign\s+gt{k}\s*=\s*.*<\s*\(\s*candidate{k}\s*\)", clean) is not None,
                 f"Missing strict compare for stage {k}")
        _require(re.search(rf"assign\s+candidate{k}\s*=\s*\{{[^,]+,\s*a_reg\[{k}:{k}\]\}}\s*;", clean) is not None,
                 f"Missing candidate{k} shift-in")
    # Also check final stage output ordering.
    q_list = ", ".join(f"q{k}" for k in range(n_stages - 1, -1, -1))
    _require(re.search(rf"assign\s+quotient{n_stages}\s*=\s*\{{\s*{q_list}\s*\}}\s*;", clean) is not None,
             "Quotient bit order mismatch")
    return {"spec": spec, "top": top, "wa": wa, "wb": wb, "n_stages": n_stages}


def generate_comb_div_candidate(
    original_source: str,
    top: str,
    *,
    split: int = 5,
    keep_take: bool = True,
) -> str:
    """Emit shared-delta / parallel-strict-compare combinational restoring divider."""
    info = _parse_comb_div(original_source, top)
    wa, wb, n_stages = info["wa"], info["wb"], info["n_stages"]
    split = int(split)
    _require(1 <= split <= wb - 1, f"split must be in [1..{wb-1}]")
    keep_attr = "(* keep *) " if keep_take else ""

    lines = [
        f"module {top} (",
        f"    input  [{wa-1}:0] A, input [{wb-1}:0] B,",
        f"    output [{wa-1}:0] result, output [{wa-1}:0] odd",
        ");",
        f"    wire [{wb-1}:0] bn = ~B;",
        f"    wire [{wb-1}:0] rem [0:{n_stages}];",
        f"    wire [{n_stages-1}:0] q;",
        f"    assign rem[{n_stages}] = {{1'b0, A[{wa-1}:{n_stages}]}};",
        "    generate",
    ]
    for s in range(n_stages - 1, -1, -1):
        lines.extend([
            f"    begin : stage{s}",
            f"        wire [{wb-1}:0] x = {{rem[{s+1}][{wb-2}:0], A[{s}]}};",
            f"        wire [{wb-1}:0] g = x & bn, p = x | bn;",
            f"        wire [{wb}:0] c, d;",
            f"        wire [{wb-1}:0] delta;",
            "        assign c[0] = 1'b1;",
            "        assign d[0] = 1'b0;",
            "        genvar i;",
            f"        for (i = 0; i < {wb}; i = i + 1) begin : bit_carry",
            "            assign delta[i] = bn[i] ^ c[i];",
            "            assign c[i+1] = delta[i] ? x[i] : bn[i];",
            "            assign d[i+1] = (x[i] ^ B[i]) ? x[i] : d[i];",
            "        end",
            f"        wire [{wb}:{split}] high;",
            f"        assign high[{split}] = 1'b0;",
            f"        for (i = {split}; i < {wb}; i = i + 1) begin : high_carry",
            "            assign high[i+1] = g[i] | (p[i] & high[i]);",
            "        end",
            f"        wire low = d[{split}];",
            f"        wire gh = high[{wb}];",
            f"        wire ph = &p[{wb-1}:{split}];",
            f"        {keep_attr}wire take = rem[{s+1}][{wb-1}] | gh | (ph & low);",
            f"        assign q[{s}] = take;",
            f"        assign rem[{s}] = x ^ ({{{wb}{{take}}}} & delta);",
            "    end",
        ])
    q_pad = wa - n_stages
    r_pad = wa - wb
    res_expr = f"{{{q_pad}'b0, q}}" if q_pad > 0 else "q"
    odd_expr = f"{{{r_pad}'b0, rem[0]}}" if r_pad > 0 else "rem[0]"
    lines.extend([
        "    endgenerate",
        f"    assign result = (|B) ? {res_expr} : {wa}'b0;",
        f"    assign odd = (|B) ? {odd_expr} : {wa}'b0;",
        "endmodule",
        "",
    ])
    return "\n".join(lines)
