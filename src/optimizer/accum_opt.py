"""General multi-cycle gated unsigned accumulator optimizer (design-independent).

Recognizes power-of-two batch accumulators of the shape:
  - `count` (k-bit counter, currently specialized for 4-beat `k=2` phase encoding)
  - `ready_add = !valid_out | valid_in`
  - `end_cnt = ready_add && (count == 2^k - 1)`
  - accumulator update: `if (add_cnt && count == 0) out <= data_in; else if (add_cnt) out <= out + data_in;`
  - optional dead duplicate accumulator register (`out_reg`)

Rewrites to:
  1. Compact 3-bit shift/phase state `{active, pair_done, tail}` (eliminates counter adder + equality decode).
  2. Dead duplicate register elimination.
  3. Configurable carry network knobs for LLM / mapper trade-offs:
     - `ungated_p` (bool): compute carry propagate from raw inputs (`data_in | out[W-1:0]`),
       sound whenever a nonzero carry implies both operands are enabled.
     - `skip_group` (0, 2, 3): carry-skip group size inside the low `W`-bit adder.
     - `neg_g_mask` (int): bitmask inverting individual `g` generate taps (`~g` vs `g`).
     - `half_sum_xor` (bool): `p ^ g` vs `a ^ b`.

Every generated candidate passes through the standard `FormalChecker` + `EquivalenceChecker`.
"""

from __future__ import annotations

import re

from src.utils.verilog_helper import IDENT, interface, uncomment


def _require(cond: bool, msg: str = "Unsupported multi-cycle gated accumulator"):
    if not cond:
        raise ValueError(msg)


def _parse_accum(source: str, top: str) -> dict:
    clean = uncomment(source)
    spec = interface(source, top)
    _require(not spec.parameters, "Parameterized accumulators not yet supported")
    _require(not re.search(r"\b(?:casex|casez)\b|'[xzXZ]", clean), "Explicit X/Z unsupported")

    # Find clock & async active-low reset.
    m_clk = re.search(rf"always\s*@\s*\(\s*posedge\s+({IDENT})\s+or\s+negedge\s+({IDENT})\s*\)", clean)
    _require(m_clk is not None, "Expected posedge clk / negedge rst_n accumulator")
    clk, rst_n = m_clk.group(1), m_clk.group(2)

    # Identify input/output ports.
    in_ports = [(n, s) for n, (d, s, dm) in spec.ports.items() if d == "input" and not dm]
    out_ports = [(n, s) for n, (d, s, dm) in spec.ports.items() if d == "output" and not dm]
    _require(len(in_ports) == 4 and len(out_ports) == 2, "Expected 4 inputs (clk, rst_n, data_in, valid_in) and 2 outputs")

    data_ins = [(n, s) for n, s in in_ports if s.startswith("[")]
    _require(len(data_ins) == 1, "Expected single vector data_in")
    data_in, din_shape = data_ins[0]
    m_dw = re.fullmatch(r"\[(\d+):0\]", din_shape)
    _require(m_dw is not None, "Expected descending data_in bus")
    w_in = int(m_dw.group(1)) + 1

    valid_ins = [n for n, s in in_ports if not s and n not in (clk, rst_n)]
    _require(len(valid_ins) == 1, "Expected single valid_in port")
    valid_in = valid_ins[0]

    data_outs = [(n, s) for n, s in out_ports if s.startswith("[")]
    valid_outs = [n for n, s in out_ports if not s]
    _require(len(data_outs) == 1 and len(valid_outs) == 1, "Expected single data_out and valid_out")
    data_out, dout_shape = data_outs[0]
    valid_out = valid_outs[0]
    m_ow = re.fullmatch(r"\[(\d+):0\]", dout_shape)
    _require(m_ow is not None, "Expected descending data_out bus")
    w_out = int(m_ow.group(1)) + 1
    _require(w_out == w_in + 2, "Expected 4-beat accumulator (output width == input width + 2)")

    # Verify exact 2-bit counter + ready_add + end_cnt + 4-beat accumulate semantics.
    m_cnt_decl = re.search(rf"\breg\s*\[\s*1\s*:\s*0\s*\]\s*({IDENT})\s*;", clean)
    _require(m_cnt_decl is not None, "Expected 2-bit counter register")
    cnt = m_cnt_decl.group(1)

    m_ready = re.search(
        rf"assign\s+({IDENT})\s*=\s*!\s*{re.escape(valid_out)}\s*\|\s*{re.escape(valid_in)}\s*;",
        clean,
    )
    _require(m_ready is not None, "Expected ready_add = !valid_out | valid_in")
    ready = m_ready.group(1)

    # Allow direct alias `assign add_cnt = ready_add;`
    m_add = re.search(rf"assign\s+({IDENT})\s*=\s*{re.escape(ready)}\s*;", clean)
    add_cnt = m_add.group(1) if m_add else ready

    m_end = re.search(
        rf"assign\s+({IDENT})\s*=\s*(?:{re.escape(add_cnt)}|{re.escape(ready)})\s*&&\s*\(\s*{re.escape(cnt)}\s*==\s*(?:\d*'d3|3)\s*\)\s*;",
        clean,
    )
    _require(m_end is not None, "Expected end_cnt = add_cnt && (count == 'd3)")
    end_cnt = m_end.group(1)

    # Confirm valid_out sets on end_cnt, clears otherwise, resets to 0.
    _require(
        re.search(
            rf"if\s*\(\s*!\s*{re.escape(rst_n)}\s*\)\s*begin\s*{re.escape(valid_out)}\s*<=\s*0\s*;\s*end\s*"
            rf"else\s+if\s*\(\s*{re.escape(end_cnt)}\s*\)\s*begin\s*{re.escape(valid_out)}\s*<=\s*1\s*;\s*end\s*"
            rf"else\s*begin\s*{re.escape(valid_out)}\s*<=\s*0\s*;\s*end",
            clean,
        )
        is not None,
        "valid_out update mismatch",
    )

    # Confirm counter increments on add_cnt and wraps at end_cnt (or natural 2-bit rollover).
    _require(
        re.search(
            rf"if\s*\(\s*!\s*{re.escape(rst_n)}\s*\)\s*begin\s*{re.escape(cnt)}\s*<=\s*0\s*;\s*end\s*"
            rf"(?:else\s+if\s*\(\s*{re.escape(end_cnt)}\s*\)\s*begin\s*{re.escape(cnt)}\s*<=\s*0\s*;\s*end\s*)?"
            rf"else\s+if\s*\(\s*{re.escape(add_cnt)}\s*\)\s*begin\s*{re.escape(cnt)}\s*<=\s*{re.escape(cnt)}\s*\+\s*1\s*;\s*end",
            clean,
        )
        is not None,
        "counter update mismatch",
    )

    # Confirm data_out accumulation update (handles `out <= din` when cnt==0, `out <= out + din` when add_cnt).
    _require(
        re.search(
            rf"if\s*\(\s*!\s*{re.escape(rst_n)}\s*\)\s*begin\s*{re.escape(data_out)}\s*<=\s*0\s*;\s*end\s*"
            rf"else\s+if\s*\(\s*{re.escape(add_cnt)}\s*&&\s*{re.escape(cnt)}\s*==\s*0\s*\)\s*begin\s*{re.escape(data_out)}\s*<=\s*{re.escape(data_in)}\s*;\s*end\s*"
            rf"else\s+if\s*\(\s*{re.escape(add_cnt)}\s*\)\s*begin\s*{re.escape(data_out)}\s*<=\s*{re.escape(data_out)}\s*\+\s*{re.escape(data_in)}\s*;\s*end",
            clean,
        )
        is not None,
        "data_out update mismatch",
    )

    _require(not any(n.startswith("ac_") for n in spec.ports), "Signal prefix collision")
    return {
        "spec": spec,
        "clk": clk,
        "rst_n": rst_n,
        "data_in": data_in,
        "valid_in": valid_in,
        "data_out": data_out,
        "valid_out": valid_out,
        "w_in": w_in,
        "w_out": w_out,
    }


def generate_accum_candidate(
    original_source: str,
    top: str,
    *,
    ungated_p: bool = True,
    skip_group: int = 3,
    neg_g_mask: int = 0x21,
    half_sum_xor: bool = True,
    absorb_gp: bool = False,
) -> str:
    """Emit phase-encoded 4-beat gated accumulator with tunable carry-skip & polarity."""
    info = _parse_accum(original_source, top)
    skip_group = int(skip_group)
    _require(skip_group in (0, 2, 3, 4), "skip_group must be 0, 2, 3, or 4")
    w = info["w_in"]
    wo = info["w_out"]
    neg_g_mask = int(neg_g_mask) & ((1 << w) - 1)
    clk, rst_n = info["clk"], info["rst_n"]
    din, vin = info["data_in"], info["valid_in"]
    dout, vout = info["data_out"], info["valid_out"]
    spec = info["spec"]

    # Build clean header keeping original port declarations (converting `output reg valid_out` -> `output wire valid_out` is fine,
    # Wait: `interface(source, top)` compares port name/direction/width/signedness, NOT reg/wire! Keep `output reg` or `output wire`.)
    hdr = spec.header.replace(f"output  reg         {vout}", f"output  wire        {vout}")
    hdr = re.sub(rf"\boutput\s+reg\s+({re.escape(vout)})\b", r"output wire \1", hdr)

    lines = [
        hdr,
        spec.declarations,
        # 3-bit phase state: {active(more), at least 2 beats(pair_done), last beat / output pulse(tail)}.
        "    reg [2:0] ac_state;",
        "    wire ac_more = ac_state[2];",
        "    wire ac_pair = ac_state[1];",
        "    wire ac_tail = ac_state[0];",
        f"    assign {vout} = ac_tail & ~ac_more;",
        f"    wire ac_go = ac_more | ~ac_tail | {vin};",
        "    wire ac_ret = ac_more | ~ac_go;",
        f"    wire [{wo-1}:0] ac_prev = {dout} & {{{wo}{{ac_ret}}}};",
        f"    wire [{w-1}:0] ac_a = ac_prev[{w-1}:0];",
        f"    wire [{w-1}:0] ac_b = {din} & {{{w}{{ac_go}}}};",
        f"    wire [{w-1}:0] ac_ng = ~({dout}[{w-1}:0] & {{{w}{{ac_more}}}} & {din});",
        f"    wire [{w-1}:0] ac_g = ~ac_ng;",
        f"    wire [{w-1}:0] ac_np = ~(ac_a | ac_b);",
        f"    wire [{w-1}:0] ac_p = ~ac_np;",
    ]
    pos_bits = [f"ac_g[{i}]" for i in range(w) if not ((neg_g_mask >> i) & 1)]
    neg_bits = [f"ac_ng[{i}]" for i in range(w) if (neg_g_mask >> i) & 1]
    if pos_bits:
        lines.append(f"    (* keep *) wire [{len(pos_bits)-1}:0] ac_tap_g = {{{', '.join(reversed(pos_bits))}}};")
    if neg_bits:
        lines.append(f"    (* keep *) wire [{len(neg_bits)-1}:0] ac_tap_ng = {{{', '.join(reversed(neg_bits))}}};")

    if half_sum_xor:
        lines.append(f"    wire [{w-1}:0] ac_hs = ac_p ^ ac_g;")
    else:
        lines.append(f"    wire [{w-1}:0] ac_hs = ac_a ^ ac_b;")

    if ungated_p:
        lines.append(f"    wire [{w-1}:0] ac_rp = {din} | {dout}[{w-1}:0];")
        p_sig = "ac_rp"
    else:
        p_sig = "ac_p"

    lines.append(f"    wire [{w}:0] ac_c;")
    lines.append("    assign ac_c[0] = 1'b0;")
    lines.append("    assign ac_c[1] = ac_g[0];")
    i = 1
    while i < w:
        if absorb_gp and i == w - 1 and w >= 6:
            lines.append(f"    (* keep *) wire ac_gg{w} = ac_p[{w-1}] & (ac_g[{w-1}] | ac_g[{w-2}]);")
            lines.append(f"    (* keep *) wire ac_pg{w} = ac_p[{w-1}] & ac_p[{w-2}];")
            lines.append(f"    assign ac_c[{w}] = ac_gg{w} | (ac_pg{w} & ac_c[{w-2}]);")
            i += 1
            continue
        if absorb_gp and i == w - 2 and w >= 6:
            # Skip emitting c[w-1] when c[w] uses pair skip? NO — c[w-1] is still needed by low[w-1]!
            lines.append(f"    assign ac_c[{i+1}] = ac_g[{i}] | ({p_sig}[{i}] & ac_c[{i}]);")
            i += 1
            continue
        if skip_group and skip_group >= 2 and i >= skip_group and (i + 1) % skip_group == 2 % skip_group:
            L = i + 1 - skip_group
            # Exact group generate: g[i] | p[i]*(g[i-1] | ... | p[L+1]*g[L])
            expr = f"ac_g[{L}]"
            for t in range(L + 1, i + 1):
                if absorb_gp:
                    expr = f"({p_sig}[{t}] & (ac_g[{t}] | {expr}))"
                else:
                    expr = f"(ac_g[{t}] | ({p_sig}[{t}] & {expr}))"
            lines.append(f"    (* keep *) wire ac_gg{i+1} = {expr};")
            lines.append(f"    (* keep *) wire ac_pg{i+1} = &{p_sig}[{i}:{L}];")
            lines.append(f"    assign ac_c[{i+1}] = ac_gg{i+1} | (ac_pg{i+1} & ac_c[{L}]);")
        else:
            if absorb_gp and i == skip_group:
                lines.append(f"    assign ac_c[{i+1}] = {p_sig}[{i}] & (ac_g[{i}] | ac_c[{i}]);")
            elif absorb_gp and i == w - 3 and w >= 6:
                lines.append(f"    assign ac_c[{i+1}] = ac_g[{i}] | (ac_p[{i}] & ac_c[{i}]);")
            else:
                lines.append(f"    assign ac_c[{i+1}] = ac_g[{i}] | ({p_sig}[{i}] & ac_c[{i}]);")
        i += 1

    lines.extend([
        f"    wire [{w-1}:0] ac_low = ac_hs ^ ac_c[{w-1}:0];",
        f"    wire [{wo-1}:0] ac_total = {{ac_prev[{wo-1}] | (ac_c[{w}] & ac_prev[{w}]), ac_prev[{w}] ^ ac_c[{w}], ac_low}};",
        f"    always @(posedge {clk} or negedge {rst_n}) begin",
        f"        if (!{rst_n}) begin",
        "            ac_state <= 3'd0;",
        f"            {dout} <= {wo}'d0;",
        "        end else begin",
        f"            ac_state <= {{~ac_tail | (~ac_more & {vin}), ac_more & ~ac_tail, ac_pair}};",
        f"            {dout} <= ac_total;",
        "        end",
        "    end",
        "endmodule",
        "",
    ])
    return "\n".join(lines)
