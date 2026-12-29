"""General IEEE-style rounding incrementer optimizer (design-independent).

Recognizes combinational rounding modules of the shape:
  - `abs_value_i` (`DAT_WIDTH`-bit unsigned significand, optional parameter)
  - `sign_i`, `round_sticky_bits_i[1:0]`, `rnd_mode_i[2:0]`, `effective_subtraction_i`
  - IEEE rounding modes `000=RNE, 001=RTZ, 010=RDN, 011=RUP, 100=RMM`, `default: 1'bx`
  - `abs_rounded_o = abs_value_i + round_up`
  - `exact_zero_o = (abs_value_i == 0) && (round_sticky_bits_i == 0)`
  - `sign_o = (exact_zero_o && effective_subtraction_i) ? (rnd_mode_i == 3'b010) : sign_i`

Rewrites to factored `advance`/`up` logic, bit-0 tie-split (`y[0]` decoupled from `x[0]`
on the carry chain), tunable skip-prefix AND taps (`skip_taps`), optional AOI/OAI
sum form on selected bits (`aoi_bits`), and exact `'x'` propagation for illegal modes `5..7`.
Non-default parameter overrides are preserved via `generate` wrapper.
"""

from __future__ import annotations

import re

from src.utils.verilog_helper import IDENT, interface, uncomment


def _require(cond: bool, msg: str = "Unsupported rounding incrementer"):
    if not cond:
        raise ValueError(msg)


def _parse_round(source: str, top: str) -> dict:
    clean = uncomment(source)
    spec = interface(source, top)
    _require(not re.search(r"\b(?:always\s*@\s*\(\s*(?:posedge|negedge))", clean), "Expected combinational module")
    ports = spec.ports
    expected_dirs = {
        "abs_value_i": "input",
        "sign_i": "input",
        "round_sticky_bits_i": "input",
        "rnd_mode_i": "input",
        "effective_subtraction_i": "input",
        "abs_rounded_o": "output",
        "sign_o": "output",
        "exact_zero_o": "output",
    }
    _require(set(ports.keys()) == set(expected_dirs.keys()), "Unexpected port set for rounding module")
    for p, d in expected_dirs.items():
        _require(ports[p][0] == d and not ports[p][2], f"Port mismatch on {p}")
    _require(ports["round_sticky_bits_i"][1] == "[1:0]", "Expected 2-bit round_sticky_bits_i")
    _require(ports["rnd_mode_i"][1] == "[2:0]", "Expected 3-bit rnd_mode_i")
    _require(ports["abs_value_i"][1] == ports["abs_rounded_o"][1], "Input/output width mismatch")

    param_name = None
    width = None
    if spec.parameters:
        _require(len(spec.parameters) == 1, "Expected at most one width parameter")
        param_name, raw_val = next(iter(spec.parameters.items()))
        raw_default = raw_val[1] if isinstance(raw_val, tuple) else raw_val
        width = int(str(raw_default).strip())
        _require(ports["abs_value_i"][1] == f"[{param_name}-1:0]", "Expected [PARAM-1:0] bus")
    else:
        m_w = re.fullmatch(r"\[(\d+):0\]", ports["abs_value_i"][1])
        _require(m_w is not None, "Expected descending abs_value_i bus")
        width = int(m_w.group(1)) + 1
    _require(width >= 4 and width <= 128, "Unsupported rounding width")

    # Verify exact IEEE rounding semantics in source.
    _require(re.search(r"case\s*\(\s*rnd_mode_i\s*\)", clean) is not None, "Expected case(rnd_mode_i)")
    _require(re.search(r"round_up\s*=\s*abs_value_i\s*\[\s*0\s*\]", clean) is not None, "Expected RNE tie-to-even")
    _require(re.search(r"default\s*:\s*round_up\s*=\s*1'bx\s*;", clean) is not None, "Expected illegal-mode 1'bx")
    _require(
        re.search(r"assign\s+abs_rounded_o\s*=\s*abs_value_i\s*\+\s*round_up\s*;", clean) is not None,
        "Expected abs_rounded_o = abs_value_i + round_up",
    )
    _require(
        re.search(
            r"assign\s+exact_zero_o\s*=\s*\(\s*abs_value_i\s*==\s*0\s*\)\s*&&\s*\(\s*round_sticky_bits_i\s*==\s*0\s*\)\s*;",
            clean,
        )
        is not None,
        "Expected exact_zero_o semantics",
    )
    _require(
        re.search(
            rf"assign\s+sign_o\s*=\s*\(\s*exact_zero_o\s*&&\s*effective_subtraction_i\s*\)\s*\?\s*\(\s*rnd_mode_i\s*==\s*(?:{IDENT}|3'b010)\s*\)\s*:\s*sign_i\s*;",
            clean,
        )
        is not None,
        "Expected sign_o semantics",
    )
    # Check localparam order matches 000..100 when named.
    for lp_name, lp_bits in (("FRM_RNE", "000"), ("FRM_RTZ", "001"), ("FRM_RDN", "010"), ("FRM_RUP", "011"), ("FRM_RMM", "100")):
        m_lp = re.search(rf"\blocalparam\s+{lp_name}\s*=\s*3'b([01]{{3}})\s*;", clean)
        if m_lp:
            _require(m_lp.group(1) == lp_bits, f"Unexpected {lp_name} encoding")
    return {"spec": spec, "top": top, "param_name": param_name, "width": width}


def generate_round_candidate(
    original_source: str,
    top: str,
    *,
    tie_split: bool = True,
    skip_taps: list[int] | tuple[int, ...] | None = None,
    shared_lo: int = 5,
    aoi_lo: int = -1,
    aoi_hi: int = -1,
) -> str:
    """Emit factored IEEE rounding incrementer with tunable carry-skip prefix and AOI sum bits."""
    info = _parse_round(original_source, top)
    w = info["width"]
    param_name = info["param_name"]
    spec = info["spec"]

    if skip_taps is None:
        if w == 24:
            taps = [8, 15]
        else:
            step = max(4, w // 3)
            taps = [t for t in range(step, w - 1, step)]
    else:
        taps = sorted({int(t) for t in skip_taps if 2 <= int(t) < w})
    shared_lo = max(0, min(w - 1, int(shared_lo)))
    aoi_lo = int(aoi_lo)
    aoi_hi = int(aoi_hi)

    body: list[str] = []
    if tie_split:
        body.extend([
            "wire non_tie = s | m2 | m1;",
            "(* keep *) wire first = x[0] & advance;",
            "assign y[0] = advance ? (~x[0] & non_tie) : x[0];",
            "wire c1 = first;",
        ])
        anchor = 1
        anchor_sig = "first"
    else:
        body.extend([
            "(* keep *) wire first = up;",
            "assign y[0] = x[0] ^ first;",
            "wire c1 = x[0] & first;",
        ])
        anchor = 0
        anchor_sig = "c1"

    # Build prefix carry stages between consecutive tap boundaries.
    tap_set = set(taps)
    cur_base = 1
    prev_prop = None
    c_sigs = {1: "c1"}
    for i in range(2, w):
        if i in tap_set:
            if prev_prop is None:
                lo_s = 1
                if tie_split and shared_lo >= 2 and shared_lo < i - 1:
                    body.append(f"wire shared = &x[{shared_lo}:{lo_s}];")
                    body.append(f"(* keep *) wire prop{i} = shared & (&x[{i-1}:{shared_lo+1}]);")
                else:
                    body.append(f"(* keep *) wire prop{i} = &x[{i-1}:{lo_s}];")
                body.append(f"wire c{i} = first & prop{i};")
            else:
                body.append(f"(* keep *) wire prop{i} = {prev_prop} & (&x[{i-1}:{cur_base}]);")
                body.append(f"wire c{i} = first & prop{i};")
            prev_prop = f"prop{i}"
            cur_base = i
            c_sigs[i] = f"c{i}"
        else:
            body.append(f"wire c{i} = &{{x[{i-1}:{cur_base}], {c_sigs[cur_base]}}};")
            c_sigs[i] = f"c{i}"

    # Emit output sum bits (optional AOI/OAI form `(x[i] | c[i]) & ~c[i+1]` on [aoi_lo..aoi_hi]).
    for i in range(1, w):
        if aoi_lo <= i <= aoi_hi and i + 1 < w:
            body.append(f"assign y[{i}] = (x[{i}] | c{i}) & ~c{i+1};")
        else:
            body.append(f"assign y[{i}] = x[{i}] ^ c{i};")

    indent = "        "
    if param_name:
        hdr = (
            f"module {top} #(\n    parameter {param_name} = {w}\n) (\n"
            f"    input wire [{param_name}-1:0]  abs_value_i,\n"
            "    input wire                  sign_i,\n"
            "    input wire [1:0]            round_sticky_bits_i,\n"
            "    input wire [2:0]            rnd_mode_i,\n"
            "    input wire                  effective_subtraction_i,\n"
            f"    output wire [{param_name}-1:0] abs_rounded_o,\n"
            "    output wire                 sign_o,\n"
            "    output wire                 exact_zero_o\n"
            ");"
        )
        width_expr = param_name
        gen_open = f"    if ({param_name} == {w}) begin : split"
        gen_else = (
            "    end else begin : other_width\n"
            "        assign y = x + (illegal ? 1'bx : up);\n"
            "    end"
        )
    else:
        hdr = spec.header
        width_expr = str(w)
        gen_open = "    begin : split"
        gen_else = "    end"

    lines = [
        hdr,
        f"    wire [{width_expr}-1:0] x = abs_value_i;",
        "    wire r = round_sticky_bits_i[1], s = round_sticky_bits_i[0];",
        "    wire m0 = rnd_mode_i[0], m1 = rnd_mode_i[1], m2 = rnd_mode_i[2];",
        "    wire illegal = m2 & (m1 | m0);",
        "    wire advance = m1 ? ((r | s) & (m0 ^ sign_i)) : (~m0 & r);",
        "    wire up = advance & (m2 | m1 | s | x[0]);",
        f"    wire [{width_expr}-1:0] y;",
        gen_open,
        *[indent + b for b in body],
        gen_else,
        "    wire mode_mask = illegal ? 1'bx : 1'b0;",
        f"    assign abs_rounded_o = y ^ {{{width_expr}{{mode_mask}}}};",
        "    assign exact_zero_o = ~|{x, r, s};",
        "    assign sign_o = (exact_zero_o & effective_subtraction_i) ? (rnd_mode_i == 3'b010) : sign_i;",
        "endmodule",
        "",
    ]
    return "\n".join(lines)
