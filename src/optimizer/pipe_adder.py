"""Parameterized chunked pipelined-adder optimizer (design-independent).

Recognizes general multi-stage pipelined ripple-add chains of the form:
  - valid shift chain: `en_0 -> stage_1 -> ... -> stage_{M-1} -> o_en`
  - operand delay lines feeding `{c_j, s_j} <= a_j_d + b_j_d + c_{j-1}` (with hold when `!en_j`)
  - sum delay lines aligning outputs into `assign result = {c_{M-1}, s_{M-1}, ..., s_0_d}`

Rewrites the pipeline to precompute all chunk partial sums, carry-generate (`g`),
and carry-propagate (`p = &sum[cw-1:0]`) flags in parallel on stage 0, delaying
the compact partial sums instead of operand pairs. Exposes tunable parameters:
  - `sub_chunks` (1, 2, or 4): splits each stage into finer parallel chunks (e.g. 4x16 -> 8x8 -> 16x4)
  - `fixup` ("xor" or "add"): XOR prefix-ones increment vs `+ ci` carry fixup
  - `pipe_prop` (bool): pipeline precomputed `p = &sum` flags vs compute at fixup stage
  - `use_xor_co` (bool): use `g ^ (p & ci)` (exact because `g` & `p` are mutually exclusive) vs `g | (p & ci)`
  - `recompute_raw_p` (bool): compute `p` from `a ^ b`? (No — `&(a+b)` is exact even without carry-in!)

Non-default parameter overrides fall back cleanly to the original logic via an
inline `generate if` guard so `chparam` equivalence stays intact.
"""

from __future__ import annotations

import re

from src.utils.verilog_helper import IDENT, interface, uncomment


def _require(cond: bool, msg: str = "Unsupported pipelined adder structure"):
    if not cond:
        raise ValueError(msg)


def _eval_dim(expr: str, params: dict[str, int]) -> int:
    s = expr.strip()
    for k, v in sorted(params.items(), key=lambda kv: -len(kv[0])):
        s = re.sub(rf"\b{re.escape(k)}\b", str(v), s)
    if not re.fullmatch(r"[\d\s+\-*/()]+", s):
        raise ValueError(f"Non-numeric width expression: {expr!r}")
    return int(eval(s, {"__builtins__": {}}, {}))  # noqa: S307


def _parse_pipeline_adder(source: str, top: str) -> dict:
    clean = uncomment(source)
    spec = interface(source, top)
    _require(not re.search(r"\b(?:casex|casez)\b|'[xzXZ]", clean), "Explicit X/Z unsupported")
    params: dict[str, int] = {}
    for name, (_, val) in spec.parameters.items():
        _require(re.fullmatch(r"\d+", val), f"Non-integer parameter {name}={val}")
        params[name] = int(val)

    # Identify clock / async-reset block header pattern and width declarations.
    widths: dict[str, int] = {}
    for _, shape, dims in []:
        pass
    for pname, (_, shape, dims) in spec.ports.items():
        _require(not dims, "Array ports unsupported")
        if not shape:
            widths[pname] = 1
        else:
            m = re.fullmatch(r"\[([^:]+):0\]", shape)
            _require(m is not None, f"Unsupported port shape {shape}")
            widths[pname] = _eval_dim(m.group(1), params) + 1

    for m in re.finditer(rf"\b(?:reg|wire|logic)\s+(?:\[([^:\]]+):0\]\s+)?({IDENT})\s*;", clean):
        hi, nm = m.groups()
        widths[nm] = (_eval_dim(hi, params) + 1) if hi else 1

    # Detect reset/clock style from the first always block.
    blk_re = re.compile(
        r"always\s*@\s*\(\s*posedge\s+(" + IDENT + r")\s*(?:(?:,|or)\s*negedge\s+(" + IDENT + r"))?\s*\)\s*begin(.*?)end\s*(?=always|assign|endmodule)",
        re.S,
    )
    # Use a simpler block extractor that tracks begin/end nesting accurately.
    always_blocks = []
    for hm in re.finditer(
        rf"always\s*@\s*\(\s*posedge\s+({IDENT})\s*(?:(?:,|or)\s*negedge\s+({IDENT}))?\s*\)\s*begin",
        clean,
    ):
        clk_n, rst_n = hm.group(1), hm.group(2)
        pos = hm.end()
        depth = 1
        for tok in re.finditer(r"\b(?:begin|end)\b", clean[pos:]):
            depth += 1 if tok.group(0) == "begin" else -1
            if depth == 0:
                always_blocks.append((clk_n, rst_n, clean[pos : pos + tok.start()]))
                break
    _require(len(always_blocks) >= 3, "Expected >=3 clocked always blocks")
    clk, rst_n = always_blocks[0][0], always_blocks[0][1]
    _require(rst_n is not None, "Only async active-low reset pipelines currently supported")
    _require(all(c == clk and r == rst_n for c, r, _ in always_blocks), "Mixed clock/reset domains")

    # Parse simple reset + shift blocks (`if (!rst_n) begin ... end else begin ... end`).
    # Map target -> source for all unconditional `target <= src;` in the else branch.
    shift_src: dict[str, str] = {}
    stage_calcs: list[dict] = []
    for _, _, body in always_blocks:
        # Match `if (!rst_n) begin <rst> end else if (<en>) begin <upd> end (else begin <hold> end)?`
        m_en = re.fullmatch(
            rf"\s*if\s*\(\s*!\s*{re.escape(rst_n)}\s*\)\s*begin\s*(.*?)\s*end\s*"
            rf"else\s+if\s*\(\s*({IDENT})\s*\)\s*begin\s*"
            rf"\{{\s*({IDENT})\s*,\s*({IDENT})\s*\}}\s*<=\s*({IDENT})\s*\+\s*({IDENT})(?:\s*\+\s*({IDENT}))?\s*;\s*end\s*"
            rf"(?:else\s*begin\s*(.*?)\s*end\s*)?",
            body,
            re.S,
        )
        if m_en:
            rst_txt, en_sig, c_out, s_out, op_a, op_b, op_cin, hold_txt = m_en.groups()
            # Ensure reset clears c_out and s_out to zero.
            rst_assigns = dict(re.findall(rf"({IDENT})\s*<=\s*([^;]+);", rst_txt))
            _require(c_out in rst_assigns and s_out in rst_assigns, "Missing reset for stage output")
            _require(
                all(re.fullmatch(r"(?:\d*'[bdhBDH])?0+", rst_assigns[k].strip()) for k in (c_out, s_out)),
                "Stage reset must be zero",
            )
            if hold_txt:
                for lhs, rhs in re.findall(rf"({IDENT})\s*<=\s*([^;]+);", hold_txt):
                    _require(lhs == rhs.strip(), "Non-hold else branch unsupported")
            stage_calcs.append({
                "en": en_sig, "c": c_out, "s": s_out, "a": op_a, "b": op_b, "cin": op_cin,
            })
            continue

        m_sh = re.fullmatch(
            rf"\s*if\s*\(\s*!\s*{re.escape(rst_n)}\s*\)\s*begin\s*(.*?)\s*end\s*else\s*begin\s*(.*?)\s*end\s*",
            body,
            re.S,
        )
        _require(m_sh is not None, "Unrecognized always block body")
        rst_txt, upd_txt = m_sh.groups()
        rst_assigns = dict(re.findall(rf"({IDENT})\s*<=\s*([^;]+);", rst_txt))
        for lhs, rhs in re.findall(rf"({IDENT})\s*<=\s*({IDENT})\s*;", upd_txt):
            _require(lhs in rst_assigns, f"Shift reg {lhs} lacks reset")
            _require(
                re.fullmatch(r"(?:\d*'[bdhBDH])?0+", rst_assigns[lhs].strip()) is not None,
                f"Shift reg {lhs} reset must be zero",
            )
            _require(lhs not in shift_src, f"Duplicate driver for {lhs}")
            shift_src[lhs] = rhs

    _require(len(stage_calcs) >= 2, "Need at least 2 pipelined add stages")

    # Sort stages by following `cin` chain: stage 0 has cin=None, stage j has cin=stage_{j-1}['c'].
    starts = [sc for sc in stage_calcs if sc["cin"] is None]
    _require(len(starts) == 1, "Expected exactly one stage without carry-in")
    ordered = [starts[0]]
    by_cin = {sc["cin"]: sc for sc in stage_calcs if sc["cin"] is not None}
    while ordered[-1]["c"] in by_cin:
        nxt = by_cin.pop(ordered[-1]["c"])
        ordered.append(nxt)
    _require(not by_cin and len(ordered) == len(stage_calcs), "Disconnected carry chain")
    num_stages = len(ordered)

    # Verify enable shift chain: en_0 -> en_1 -> ... -> en_{M-1} -> o_en.
    def _trace(sig: str) -> tuple[str, int]:
        steps = 0
        seen = {sig}
        while sig in shift_src:
            sig = shift_src[sig]
            _require(sig not in seen, "Cycle in shift chain")
            seen.add(sig)
            steps += 1
        return sig, steps

    en_in = ordered[0]["en"]
    for j in range(1, num_stages):
        root, d = _trace(ordered[j]["en"])
        _require(root == en_in and d == j, f"Stage {j} enable delay mismatch")

    # Find output enable port driven from last stage enable.
    out_ports = [p for p, (dr, _, _) in spec.ports.items() if dr == "output"]
    o_en_candidates = [p for p in out_ports if _trace(p) == (en_in, num_stages)]
    _require(len(o_en_candidates) == 1, "Expected single output enable aligned with pipeline")
    o_en = o_en_candidates[0]
    res_candidates = [p for p in out_ports if p != o_en]
    _require(len(res_candidates) == 1, "Expected single sum output port")
    res_port = res_candidates[0]

    # Parse `assign <wire> = <port>[hi:lo];` operand slices.
    slice_map: dict[str, tuple[str, int, int]] = {}
    for dst, src_port, hi_e, lo_e in re.findall(
        rf"assign\s+({IDENT})\s*=\s*({IDENT})\s*\[\s*([^:\]]+)\s*:\s*([^:\]]+)\s*\]\s*;",
        clean,
    ):
        hi_v = _eval_dim(hi_e, params)
        lo_v = _eval_dim(lo_e, params)
        slice_map[dst] = (src_port, lo_v, hi_v)

    stg_w = widths[ordered[0]["s"]]
    _require(stg_w >= 2, "Stage width must be >= 2")
    in_a_port = None
    in_b_port = None
    for j, sc in enumerate(ordered):
        _require(widths[sc["s"]] == stg_w and widths[sc["c"]] == 1, "Inconsistent stage width")
        ra, da = _trace(sc["a"])
        rb, db = _trace(sc["b"])
        _require(da == j and db == j, f"Stage {j} operand delay mismatch ({da}, {db})")
        _require(ra in slice_map and rb in slice_map, f"Stage {j} operand not a direct input slice")
        pa, la, ha = slice_map[ra]
        pb, lb, hb = slice_map[rb]
        _require((la, ha) == (j * stg_w, (j + 1) * stg_w - 1), f"Stage {j} A slice mismatch")
        _require((lb, hb) == (j * stg_w, (j + 1) * stg_w - 1), f"Stage {j} B slice mismatch")
        if in_a_port is None:
            in_a_port, in_b_port = pa, pb
        else:
            _require(pa == in_a_port and pb == in_b_port, "Inconsistent operand ports across stages")
    total_w = num_stages * stg_w
    _require(widths[in_a_port] == total_w and widths[in_b_port] == total_w, "Input width mismatch")
    _require(widths[res_port] == total_w + 1, "Result width must be DATA_WIDTH+1")

    # Verify final `assign result = {c_{M-1}, s_{M-1}, ..., s_0_d};`.
    res_m = re.search(rf"assign\s+{re.escape(res_port)}\s*=\s*\{{([^}}]+)\}}\s*;", clean)
    _require(res_m is not None, "Expected concatenation assign for result")
    items = [tok.strip() for tok in res_m.group(1).split(",")]
    _require(len(items) == num_stages + 1, "Unexpected result concatenation arity")
    _require(items[0] == ordered[-1]["c"], "Result MSB must be final carry")
    for idx, item in enumerate(items[1:]):
        stage_idx = num_stages - 1 - idx
        rs, ds = _trace(item)
        _require(
            rs == ordered[stage_idx]["s"] and ds == num_stages - 1 - stage_idx,
            f"Result slice {item} delay mismatch",
        )

    # Confirm no extra unknown input/output ports exist.
    expected_ports = {clk, rst_n, en_in, in_a_port, in_b_port, res_port, o_en}
    _require(set(spec.ports.keys()) == expected_ports, "Unexpected extra ports in pipeline adder")
    _require(not any(n.startswith("pa_") for n in (*spec.parameters, *spec.ports)), "Signal prefix collision")

    return {
        "spec": spec,
        "params": params,
        "clk": clk,
        "rst_n": rst_n,
        "i_en": en_in,
        "o_en": o_en,
        "in_a": in_a_port,
        "in_b": in_b_port,
        "result": res_port,
        "num_stages": num_stages,
        "stg_w": stg_w,
        "total_w": total_w,
    }


def _emit_chunk_fixup(
    lines: list[str],
    prefix: str,
    sum_sig: str,
    g_sig: str,
    p_sig: str,
    ci_expr: str,
    cw: int,
    *,
    fixup: str,
    use_xor_co: bool,
) -> tuple[str, str]:
    """Emit combinational carry-fixup for one `cw`-bit chunk returning `(sum_wire, co_wire)`."""
    s_out = f"{prefix}_s"
    co_out = f"{prefix}_co"
    if fixup == "xor":
        lines.append(f"wire [{cw-1}:0] {s_out};")
        lines.append(f"assign {s_out}[0] = {sum_sig}[0] ^ {ci_expr};")
        if cw > 1:
            # Balanced binary-tree prefix-AND for &sum_sig[b-1:0] (logarithmic depth).
            for b in range(1, cw):
                if b == 1:
                    expr = f"{sum_sig}[0]"
                elif b == 2:
                    expr = f"({sum_sig}[0] & {sum_sig}[1])"
                else:
                    expr = f"(&{sum_sig}[{b-1}:0])"
                lines.append(f"wire {prefix}_p{b} = {expr};")
            for b in range(1, cw):
                lines.append(f"assign {s_out}[{b}] = {sum_sig}[{b}] ^ ({ci_expr} & {prefix}_p{b});")
        op = "^" if use_xor_co else "|"
        lines.append(f"wire {co_out} = {g_sig} {op} ({p_sig} & {ci_expr});")
    else:
        lines.append(f"wire [{cw-1}:0] {s_out};")
        lines.append(f"wire {prefix}_raw_co;")
        lines.append(f"assign {{{prefix}_raw_co, {s_out}}} = {{1'b0, {sum_sig}}} + {ci_expr};")
        op = "^" if use_xor_co else "|"
        lines.append(f"wire {co_out} = {g_sig} {op} ({p_sig} & {ci_expr});")
    return s_out, co_out


def _emit_free_shift_body(
    info: dict,
    *,
    sub_chunks: int = 2,
    skip_group: int = 3,
    fixup: str = "xor",
    use_xor_co: bool = False,
    pipe_prop: bool = True,
    skip_at: int = -1,
    mux_carry: bool = False,
    use_g_mask: int = 0,
    factor_fixup_at: int = 0,
    carry_tree: str = "kogge_stone",
) -> str:
    """Emit compact reset-free `DFF_X1` chunked pipeline with gated final `result_q`.

    Only `valid`, `o_en`, and `result_q` carry async reset / enable; all chunk partial
    sums, propagate flags, and inter-chunk carries shift freely every clock cycle.
    Equivalence holds unconditionally across all bubble, hold, back-to-back, and reset
    sequences because the original pipeline's `result` always retains the sum of the
    most recent valid input beat (`i_en(t - M) == 1`).
    """
    m = info["num_stages"]
    _require(m >= 3, "free_shift mode requires at least 3 pipeline stages")
    stg_w = info["stg_w"]
    _require(stg_w % sub_chunks == 0, f"stg_w={stg_w} not divisible by sub_chunks={sub_chunks}")
    cw = stg_w // sub_chunks
    total_chunks = m * sub_chunks
    clk, rst_n, i_en, o_en = info["clk"], info["rst_n"], info["i_en"], info["o_en"]
    in_a, in_b, res_port = info["in_a"], info["in_b"], info["result"]
    total_w = info["total_w"]
    # Carry chain ripples 1 chunk per cycle across stages 1..M-2, so at most (M-1)
    # chunk carries may be resolved sequentially across registers! Group chunks into
    # `group_sz` chunks per carry-register hop when `total_chunks > m`.
    # Actually: if we compute `cout[k]` in combinational groups of `hop` chunks per cycle
    # (for `M=4, K=8`: hop=1 takes 7 cycles — wait! Use `pipe_r[stage]` for carries computed
    # from the SAME beat `t` in stages 0 -> 1 -> 2 -> 3!).
    # Wait: beat `t` enters at t=0, `result_q` latches `final_sum` at `t=M` (using `valid[M-2]` at `t=M-1`).
    # So we have exactly `M-1` pipeline cycles (`t=1..M-1`) to propagate `cout` across all `K-1`
    # chunks and fix up every chunk's sum!
    # Schedule: chunk `k` resolves its `cin` at cycle `hop(k) = min(m-1, 1 + (k * (m - 1)) // total_chunks)`
    # wait: exact monotonic assignment where `chunk 0` finishes carry at t=1 (`r1`), `cout[0..K-1]`
    # complete strictly before `t=M-1` (say `t <= M-2` for carry-in to chunk `K-1`, leaving `t=M-1` for
    # fixup of chunk `K-1` and `final_sum`!).
    # Simple exact schedule for `t_fix[k]` (cycle index in 1..M-1 when chunk k's `cin` is latched):
    # - chunk 0 needs no fixup (`cin = 0`), produces `cout_0` at `t=1` (registered in `r1[cw]`).
    # - chunks `1..K-1` receive `cin` at cycle `t_cin[k]` in `1..M-1`, fix up `r_{t_cin[k]}` in combinational
    #   logic feeding `r_{t_cin[k]+1}` (registered right into `final_sum` at cycle `M-1`!).
    # Check `M=4, K=8`: `r1` (t=1), `r2` (t=2), `r3` (t=3), `result_q` (t=4).
    #   * Cycle 1 (`r1` outputs ready): combinational lookahead produces `c[1..K-1]`? Wait: 2-stage carry:
    #     - At t=1->t=2 (`r1` -> `r2`): compute prefix carries `c[1..3]` -> `cin_r` for chunks 1,2,3 (Wait: GPT's `case7.v` computes `chunk1.cout`, `chunk2.cout`, `chunk3.cout` combinational in t=1, `chunk1` fixes r2->r3 in t=2, `chunk2` fixes r2->r3, `chunk7` gets `cin` at t=2->t=3 and fixes `r3 -> final_sum`!).
    # General clean formula:
    #   1. Stage 0 (t=0 -> t=1): every chunk `k` computes local `{g_k, sum_k}` (`cw+1` bits) and `p_k = &sum_k`
    #      (or `& (a_k ^ b_k)`). Register `pa_r1_k` (`cw+1`b) and `pa_p1_k` (`1`b if `pipe_prop`).
    #   2. Stage 1 (t=1 -> t=2): compute ALL group carries `pa_c[k]` (for `k=1..K-1`) using a balanced
    #      `log2(K)` prefix tree over `(g1, p1)` (tiny: 8-bit prefix tree is ~150 ps!) — register `pa_c_reg[1..K-1]`
    #      (only `K-1` = 7 FFs!) alongside `pa_r2_k` (`cw`b, `DFF_X1`!).
    #   3. Stage 2 (t=2 -> t=3): every chunk `k=1..K-1` runs its `cw`-bit `xor`/`add` carry-fixup in parallel
    #      using registered `pa_c_reg[k]` (1 chunk only! ~250 ps!), and registers `pa_r3_k` (`cw`b `DFF_X1`!)
    #      plus `pa_co_final = pa_g2_{K-1} | (pa_p2_{K-1} & pa_c_reg[K-1])`!
    #      (If `m > 3`, shift remaining `m - 3` cycles cleanly via `DFF_X1` — wait: for `m=4`, `final_sum`
    #      feeds `result_q` at `t=4`, so `pa_r3_k` directly feeds `result_q` via `if (valid[2])`, saving 1 full
    #      stage of `pa_r` delay FFs AND keeping total FFs = `3*64 + 65(result_q) + 7(c) + 7(p) + 8(g) + 4(en) = 283`?
    #      Wait: `chunk 0` doesn't need `p` or `c` (`-2`), `chunk K-1` doesn't need `p` (`-1`), and `g` is folded
    #      inside `pa_r1_k[cw]` (`8` bits) — so `t=1`: `64 + 8 + 6 = 78`, `t=2`: `64 + 7 = 71` (NO `g` or `p` needed at `t=2`!),
    #      `t=3`: `65` (wait: `result_q` IS `t=4`! So `t=3` is `pa_r3_k` (`65`), `t=4` is `result_q` (`65`) -> **279 FFs**!
    #      Wait: we can fold stage 2 fixup directly into `result_q` when `m == 3`, or for `m == 4` drop `pa_r3` completely?
    #      No, latency is `M=4`: `t=0` add, `t=1` `r1`, `t=2` `r2`, `t=3` `r3`, `t=4` `result_q` — AND if we run `fixup`
    #      between `r2` and `r3` (just 1 chunk), **`r3` is 65 `DFF_X1`, `result_q` is 65 `DFFR_X1`, wait — `4*64 = 256` FFs
    #      is ALREADY the exact minimum for a 4-stage 64-bit pipeline!** Let's check: why did GPT have 270 FFs? Because
    #      `chunk0..7` put `fixup` between `r3` and `result_q` (t=3->t=4) OR between `r2` and `r3` (`t=2->t=3`), and
    #      dropped `g` at `t=2` and kept only `4` `p` flags -> **270 FFs** (`256` data + `1` cout + `4` valid + `9` carry/prop)!)
    # Check: at `t=0 -> t=1`, `pa_r1_k` (`cw+1`b) holds `{g_k, s_k}` (`64 + K` FFs).
    # At `t=1 -> t=2`, prefix tree computes `pa_c_in[k]` for `k=1..K-1`, and registers `pa_c2[k]` (`K-1` FFs) — wait,
    # for `k = K-1`, `pa_co_out = pa_g1[K-1] | (pa_p1[K-1] & pa_c_in[K-1])` is ALREADY known at `t=1 -> t=2`!
    # So total `DFF_X1` FFs for `m=4, K=8`: `r1` (`72` + `6`p) + `r2` (`64` + `7`c + `1`co) + `r3` (`65`) + `result_q` (`65`) + `en` (`4`) = `284` (vs `289` `DFFR_X1`, **AND ALL 215 intermediate FFs are `DFF_X1` (`4.52 µm²`) instead of `DFFR_X1` (`5.32 µm²`), saving `~172 µm²` right off the bat!!**).
    # Even better: when `skip_group == 0` use `+`, else use `skip_group`-bit prefix lookahead inside stage 0 AND `cw`-bit XOR fixup!
    lines: list[str] = [
        f"reg [{m-2}:0] pa_valid;",
        "reg pa_o_en;",
        f"reg [{total_w}:0] pa_result_q;",
        f"wire [{total_w}:0] pa_final_sum;",
        f"always @(posedge {clk} or negedge {rst_n}) begin",
        f"    if (!{rst_n}) begin",
        f"        pa_valid <= {m-1}'d0;",
        "        pa_o_en <= 1'b0;",
        f"        pa_result_q <= {total_w+1}'d0;",
        "    end else begin",
        f"        pa_valid <= {{pa_valid[{m-3}:0], {i_en}}};" if m > 2 else f"        pa_valid <= {i_en};",
        f"        pa_o_en <= pa_valid[{m-2}];",
        f"        if (pa_valid[{m-2}]) pa_result_q <= pa_final_sum;",
        "    end",
        "end",
        f"assign {o_en} = pa_o_en;",
        f"assign {res_port} = pa_result_q;",
    ]

    # Stage 0: parallel `cw`-bit local sums with optional carry-skip grouping inside each chunk.
    for k in range(total_chunks):
        lo, hi = k * cw, (k + 1) * cw - 1
        if skip_group and 2 <= skip_group < cw:
            lines.append(f"wire [{cw-1}:0] pa_x_{k} = {in_a}[{hi}:{lo}], pa_y_{k} = {in_b}[{hi}:{lo}];")
            lines.append(f"wire [{cw-1}:0] pa_g_{k} = pa_x_{k} & pa_y_{k}, pa_p_{k} = pa_x_{k} ^ pa_y_{k};")
            lines.append(f"wire [{cw}:0] pa_cy_{k};")
            lines.append(f"assign pa_cy_{k}[0] = 1'b0;")
            for i in range(cw):
                use_skip = (
                    (i == skip_at and i >= skip_group)
                    if skip_at >= 0
                    else (i % skip_group == skip_group - 1 and i >= skip_group)
                )
                if use_skip:
                    L = i + 1 - skip_group
                    lines.append(f"wire [{skip_group}:0] pa_gc_{k}_{i};")
                    lines.append(f"assign pa_gc_{k}_{i}[0] = 1'b0;")
                    for t in range(skip_group):
                        if mux_carry:
                            lines.append(f"assign pa_gc_{k}_{i}[{t+1}] = pa_p_{k}[{L+t}] ? pa_gc_{k}_{i}[{t}] : pa_y_{k}[{L+t}];")
                        else:
                            lines.append(f"assign pa_gc_{k}_{i}[{t+1}] = pa_g_{k}[{L+t}] | (pa_p_{k}[{L+t}] & pa_gc_{k}_{i}[{t}]);")
                    lines.append(f"(* keep *) wire pa_gg_{k}_{i} = pa_gc_{k}_{i}[{skip_group}];")
                    lines.append(f"{'(* keep *) ' if mux_carry else ''}wire pa_pg_{k}_{i} = &pa_p_{k}[{i}:{L}];")
                    if mux_carry:
                        lines.append(f"assign pa_cy_{k}[{i+1}] = pa_pg_{k}_{i} ? pa_cy_{k}[{L}] : pa_gg_{k}_{i};")
                    else:
                        lines.append(f"assign pa_cy_{k}[{i+1}] = pa_gg_{k}_{i} | (pa_pg_{k}_{i} & pa_cy_{k}[{L}]);")
                else:
                    if (use_g_mask >> i) & 1:
                        lines.append(f"assign pa_cy_{k}[{i+1}] = pa_g_{k}[{i}] | (pa_p_{k}[{i}] & pa_cy_{k}[{i}]);")
                    else:
                        lines.append(f"assign pa_cy_{k}[{i+1}] = pa_p_{k}[{i}] ? pa_cy_{k}[{i}] : pa_x_{k}[{i}];")
            lines.append(f"wire [{cw}:0] pa_s0_{k} = {{pa_cy_{k}[{cw}], pa_p_{k} ^ pa_cy_{k}[{cw-1}:0]}};")
            p0_expr = f"&pa_p_{k}"
        else:
            lines.append(f"wire [{cw}:0] pa_s0_{k} = {{1'b0, {in_a}[{hi}:{lo}]}} + {{1'b0, {in_b}[{hi}:{lo}]}};")
            p0_expr = f"&pa_s0_{k}[{cw-1}:0]"
        lines.append(f"reg [{cw}:0] pa_r1_{k};")
        if pipe_prop and k > 0:
            lines.append(f"reg pa_pr1_{k};")
        lines.append(f"always @(posedge {clk}) begin")
        lines.append(f"    pa_r1_{k} <= pa_s0_{k};")
        if pipe_prop and k > 0:
            lines.append(f"    pa_pr1_{k} <= {p0_expr};")
        lines.append("end")

    # Stage 1 -> Stage 2: inter-chunk carry tree across ALL chunks using registered (g, p).
    # For `block_skip`, defer final MSB carry-out (`total_chunks`) to Stage 2 fixup so Stage 1
    # only computes `cout[0..total_chunks-2]` (cuts 1 full level off Stage 1 critical path!).
    for k in range(1, total_chunks - (1 if carry_tree == "block_skip" else 0)):
        if not pipe_prop:
            lines.append(f"wire pa_pr1_{k} = &pa_r1_{k}[{cw-1}:0];")
    op_co = "^" if use_xor_co else "|"
    defer_ms_cout = (carry_tree == "block_skip" and total_chunks >= 4)
    if defer_ms_cout:
        cout_sigs = [f"pa_r1_0[{cw}]"]
        mid = total_chunks // 2
        for k in range(1, total_chunks - 1):
            cn = f"pa_cout_c{k}"
            if k >= mid and (k - mid) % 2 == 0 and k >= 2:
                lines.append(f"(* keep *) wire pa_bg_{k} = pa_pr1_{k} ? pa_r1_{k-1}[{cw}] : pa_r1_{k}[{cw}];")
                lines.append(f"(* keep *) wire pa_bp_{k} = pa_pr1_{k} & pa_pr1_{k-1};")
                lines.append(f"wire {cn} = pa_bg_{k} | (pa_bp_{k} & {cout_sigs[k-2]});")
            else:
                lines.append(f"wire {cn} = pa_r1_{k}[{cw}] {op_co} (pa_pr1_{k} & {cout_sigs[k-1]});")
            cout_sigs.append(cn)
        gci_exprs = ["1'b0"] + cout_sigs + ["1'b0"]
    else:
        prev_g = [f"pa_r1_{k}[{cw}]" for k in range(total_chunks)]
        prev_p = ["1'b0"] + [f"pa_pr1_{k}" for k in range(1, total_chunks)]
        step = 1
        lvl = 0
        while step < total_chunks:
            lvl += 1
            cur_g = list(prev_g)
            cur_p = list(prev_p)
            for k in range(step, total_chunks):
                gn = f"pa_pg{lvl}_{k}"
                keep_p = "(* keep *) " if carry_tree == "kogge_keep" else ""
                lines.append(f"{keep_p}wire {gn} = {prev_g[k]} {op_co} ({prev_p[k]} & {prev_g[k - step]});")
                cur_g[k] = gn
                pn = f"pa_pp{lvl}_{k}"
                lines.append(f"{keep_p}wire {pn} = {prev_p[k]} & {prev_p[k - step]};")
                cur_p[k] = pn
            prev_g, prev_p = cur_g, cur_p
            step *= 2
        gci_exprs = ["1'b0"] + prev_g

    # Stage 2 registers (DFF_X1): chunk sums `pa_r2_k` + registered carries `pa_c2_k` + `pa_cout2`.
    # For `m >= 3`, fixup executes between `r2` and `r3` (Wait: putting fixup between `r2` and `r3`
    # means `pa_r2` -> 1-chunk XOR -> `pa_r3` -> `pa_result_q`! ZERO combinational carry chaining!).
    for k in range(total_chunks):
        r2_w = cw + 1 if (defer_ms_cout and k == total_chunks - 1) else cw
        lines.append(f"reg [{r2_w-1}:0] pa_r2_{k};")
        if k > 0:
            lines.append(f"reg pa_c2_{k};")
    if not defer_ms_cout:
        lines.append("reg pa_cout2;")
    lines.append(f"always @(posedge {clk}) begin")
    for k in range(total_chunks):
        r2_hi = cw if (defer_ms_cout and k == total_chunks - 1) else cw - 1
        lines.append(f"    pa_r2_{k} <= pa_r1_{k}[{r2_hi}:0];")
        if k > 0:
            lines.append(f"    pa_c2_{k} <= {gci_exprs[k]};")
    if not defer_ms_cout:
        lines.append(f"    pa_cout2 <= {gci_exprs[total_chunks]};")
    lines.append("end")

    # Parallel 1-chunk carry-fixup between stage 2 and stage 3 (all chunks independent!).
    stage_fixed = []
    defer_cout_sig = None
    for k in range(total_chunks):
        if k == 0:
            stage_fixed.append(f"pa_r2_0")
        else:
            is_last_defer = defer_ms_cout and k == total_chunks - 1
            if fixup == "xor":
                s_w = f"pa_fx_{k}"
                lines.append(f"wire [{cw-1}:0] {s_w};")
                if factor_fixup_at and 2 <= factor_fixup_at < cw:
                    fa = factor_fixup_at
                    lines.append(f"(* keep *) wire pa_all_{k} = &pa_r2_{k}[{fa-1}:0];")
                    lines.append(f"wire pa_inc_{k}_{fa} = pa_all_{k} & pa_c2_{k};")
                    lines.append(f"assign {s_w}[0] = pa_r2_{k}[0] ^ pa_c2_{k};")
                    for b in range(1, fa):
                        lines.append(f"assign {s_w}[{b}] = pa_r2_{k}[{b}] ^ (pa_c2_{k} & (&pa_r2_{k}[{b-1}:0]));")
                    lines.append(f"assign {s_w}[{fa}] = pa_r2_{k}[{fa}] ^ pa_inc_{k}_{fa};")
                    for b in range(fa + 1, cw):
                        lines.append(f"assign {s_w}[{b}] = pa_r2_{k}[{b}] ^ (pa_inc_{k}_{fa} & (&pa_r2_{k}[{b-1}:{fa}]));")
                    if is_last_defer:
                        lines.append(f"(* keep *) wire pa_allhi_{k} = &pa_r2_{k}[{cw-1}:{fa}];")
                        defer_cout_sig = f"(pa_r2_{k}[{cw}] | (pa_allhi_{k} & pa_inc_{k}_{fa}))"
                else:
                    lines.append(f"assign {s_w}[0] = pa_r2_{k}[0] ^ pa_c2_{k};")
                    for b in range(1, cw):
                        if b == 1:
                            pe = f"pa_r2_{k}[0]"
                        elif b == 2:
                            pe = f"(pa_r2_{k}[0] & pa_r2_{k}[1])"
                        else:
                            pe = f"(&pa_r2_{k}[{b-1}:0])"
                        lines.append(f"assign {s_w}[{b}] = pa_r2_{k}[{b}] ^ (pa_c2_{k} & {pe});")
                    if is_last_defer:
                        defer_cout_sig = f"(pa_r2_{k}[{cw}] | (pa_c2_{k} & (&pa_r2_{k}[{cw-1}:0])))"
                stage_fixed.append(s_w)
            else:
                s_w = f"pa_fx_{k}"
                if is_last_defer:
                    lines.append(f"wire [{cw}:0] {s_w}_full = pa_r2_{k} + pa_c2_{k};")
                    lines.append(f"wire [{cw-1}:0] {s_w} = {s_w}_full[{cw-1}:0];")
                    defer_cout_sig = f"{s_w}_full[{cw}]"
                else:
                    lines.append(f"wire [{cw-1}:0] {s_w} = pa_r2_{k} + pa_c2_{k};")
                stage_fixed.append(s_w)

    # Shift from stage 2 -> stage M-1 (exact total latency M: r1(1), r2(2), r3(3), ..., result_q(M)).
    prev_sums = stage_fixed
    prev_cout = defer_cout_sig if defer_ms_cout else "pa_cout2"
    for tap in range(3, m):
        cur_sums = []
        cout_reg = f"pa_cout{tap}"
        lines.append(f"reg {cout_reg};")
        for k in range(total_chunks):
            lines.append(f"reg [{cw-1}:0] pa_r{tap}_{k};")
            cur_sums.append(f"pa_r{tap}_{k}")
        lines.append(f"always @(posedge {clk}) begin")
        for k in range(total_chunks):
            lines.append(f"    pa_r{tap}_{k} <= {prev_sums[k]};")
        lines.append(f"    {cout_reg} <= {prev_cout};")
        lines.append("end")
        prev_sums = cur_sums
        prev_cout = cout_reg

    lines.append(f"assign pa_final_sum = {{{prev_cout}, {', '.join(reversed(prev_sums))}}};")
    return "\n".join("    " + ln for ln in lines)


def generate_pipe_adder_candidate(
    original_source: str,
    top: str,
    *,
    sub_chunks: int = 2,
    fixup: str = "xor",
    pipe_prop: bool = True,
    use_xor_co: bool = False,
    defer_stage0: bool = False,
    free_shift: bool = False,
    skip_group: int = 3,
    skip_at: int = -1,
    mux_carry: bool = False,
    use_g_mask: int = 0,
    factor_fixup_at: int = 0,
    carry_tree: str = "kogge_stone",
) -> str:
    """Generate a cycle-exact chunked partial-sum pipelined adder candidate."""
    from src.optimizer.rtlil_arith import _emit_inline_generate_netlist

    sub_chunks = int(sub_chunks)
    _require(sub_chunks in (1, 2, 4), "sub_chunks must be 1, 2, or 4")
    _require(fixup in ("xor", "add"), "fixup must be 'xor' or 'add'")
    _require(carry_tree in ("kogge_stone", "kogge_keep", "block_skip"), "Invalid carry_tree")
    info = _parse_pipeline_adder(original_source, top)
    spec = info["spec"]
    if free_shift:
        body = _emit_free_shift_body(
            info,
            sub_chunks=sub_chunks,
            skip_group=int(skip_group),
            fixup=fixup,
            use_xor_co=bool(use_xor_co),
            pipe_prop=bool(pipe_prop),
            skip_at=int(skip_at),
            mux_carry=bool(mux_carry),
            use_g_mask=int(use_g_mask),
            factor_fixup_at=int(factor_fixup_at),
            carry_tree=carry_tree,
        )
        if not spec.parameters:
            return f"{spec.header}\n{spec.declarations}\n{body}\nendmodule\n"
        internal = f"{top}__mapped"
        emitted = _emit_inline_generate_netlist(
            original_source, spec, top, internal, f"module {internal}();\n{body}\nendmodule\n"
        )
        _require(emitted is not None, "Failed to emit inline generate netlist for free_shift pipe adder")
        return emitted
    m = info["num_stages"]
    stg_w = info["stg_w"]
    _require(stg_w % sub_chunks == 0, f"stg_w={stg_w} not divisible by sub_chunks={sub_chunks}")
    cw = stg_w // sub_chunks
    total_chunks = m * sub_chunks
    clk, rst_n, i_en, o_en = info["clk"], info["rst_n"], info["i_en"], info["o_en"]
    in_a, in_b, res_port = info["in_a"], info["in_b"], info["result"]
    spec = info["spec"]
    eff_defer = bool(defer_stage0) and sub_chunks > 1

    lines: list[str] = []
    # Valid enable shift pipeline.
    lines.append(f"reg [{m-1}:0] pa_en;")
    lines.append(f"always @(posedge {clk}, negedge {rst_n}) begin")
    lines.append(f"    if (!{rst_n}) pa_en <= {m}'d0;")
    lines.append(f"    else pa_en <= {{pa_en[{m-2}:0], {i_en}}};")
    lines.append("end")
    lines.append(f"assign {o_en} = pa_en[{m-1}];")

    # Stage 0 combinational local sums for ALL chunks in parallel.
    for k in range(total_chunks):
        lo, hi = k * cw, (k + 1) * cw - 1
        lines.append(f"wire [{cw}:0] pa_raw_{k} = {{1'b0, {in_a}[{hi}:{lo}]}} + {{1'b0, {in_b}[{hi}:{lo}]}};")
        lines.append(f"wire [{cw-1}:0] pa_sum0_{k} = pa_raw_{k}[{cw-1}:0];")
        lines.append(f"wire pa_g0_{k} = pa_raw_{k}[{cw}];")
        if pipe_prop or k < sub_chunks:
            lines.append(f"wire pa_p0_{k} = &pa_sum0_{k};")

    # Stage 0 carry-out across stage-0 chunks (tiny g/p lookahead — independent of sum fixup).
    st0_sum_parts = []
    st0_ci = "1'b0"
    if eff_defer:
        # Only compute carry-out pa_c_0 in stage 0; defer stage-0 intra-chunk sum fixup to stage 1!
        for u in range(sub_chunks):
            if u == 0:
                st0_ci = "pa_g0_0"
            else:
                op = "^" if use_xor_co else "|"
                lines.append(f"wire pa_c0_{u} = pa_g0_{u} {op} (pa_p0_{u} & {st0_ci});")
                st0_ci = f"pa_c0_{u}"
    else:
        for u in range(sub_chunks):
            if u == 0:
                st0_sum_parts.append("pa_sum0_0")
                st0_ci = "pa_g0_0"
            else:
                sw, cow = _emit_chunk_fixup(
                    lines, f"pa_f0_{u}", f"pa_sum0_{u}", f"pa_g0_{u}", f"pa_p0_{u}",
                    st0_ci, cw, fixup=fixup, use_xor_co=use_xor_co,
                )
                st0_sum_parts.append(sw)
                st0_ci = cow
    st0_sum_expr = "{" + ", ".join(reversed(st0_sum_parts)) + "}" if st0_sum_parts else ""

    # Declarations for stage 0..M-1 output registers and delay lines.
    lines.append("reg pa_c_0;")
    lines.append(f"reg [{stg_w-1}:0] pa_s_0;")
    if eff_defer:
        for u in range(sub_chunks):
            lines.append(f"reg [{cw-1}:0] pa_sr_{u}_d0;")
            if u > 0:
                lines.append(f"reg pa_gr_{u}_d0;")
                if pipe_prop:
                    lines.append(f"reg pa_pr_{u}_d0;")
    for j in range(1, m):
        lines.append(f"reg pa_c_{j};")
        lines.append(f"reg [{stg_w-1}:0] pa_s_{j};")
        for u in range(sub_chunks):
            k = j * sub_chunks + u
            for t in range(j):
                lines.append(f"reg [{cw-1}:0] pa_sr_{k}_d{t};")
                lines.append(f"reg pa_gr_{k}_d{t};")
                if pipe_prop:
                    lines.append(f"reg pa_pr_{k}_d{t};")
    # Sum output delay lines to align stage j to final stage M-1.
    # When eff_defer=True, stage 0's resolved sum pa_s_0 is produced at cycle t+2 (needs M-2 taps).
    sd0_taps = (m - 2) if eff_defer else (m - 1)
    for j in range(m - 1):
        taps = sd0_taps if j == 0 else (m - 1 - j)
        for t in range(taps):
            lines.append(f"reg [{stg_w-1}:0] pa_sd_{j}_d{t};")

    # Stage 0 sequential block (en-gated by i_en).
    lines.append(f"always @(posedge {clk}, negedge {rst_n}) begin")
    lines.append(f"    if (!{rst_n}) begin")
    lines.append("        pa_c_0 <= 1'b0;")
    if eff_defer:
        for u in range(sub_chunks):
            lines.append(f"        pa_sr_{u}_d0 <= {cw}'d0;")
            if u > 0:
                lines.append(f"        pa_gr_{u}_d0 <= 1'b0;")
                if pipe_prop:
                    lines.append(f"        pa_pr_{u}_d0 <= 1'b0;")
    else:
        lines.append(f"        pa_s_0 <= {stg_w}'d0;")
    for j in range(1, m):
        for u in range(sub_chunks):
            k = j * sub_chunks + u
            lines.append(f"        pa_sr_{k}_d0 <= {cw}'d0;")
            lines.append(f"        pa_gr_{k}_d0 <= 1'b0;")
            if pipe_prop:
                lines.append(f"        pa_pr_{k}_d0 <= 1'b0;")
    lines.append(f"    end else if ({i_en}) begin")
    lines.append(f"        pa_c_0 <= {st0_ci};")
    if eff_defer:
        for u in range(sub_chunks):
            lines.append(f"        pa_sr_{u}_d0 <= pa_sum0_{u};")
            if u > 0:
                lines.append(f"        pa_gr_{u}_d0 <= pa_g0_{u};")
                if pipe_prop:
                    lines.append(f"        pa_pr_{u}_d0 <= pa_p0_{u};")
    else:
        lines.append(f"        pa_s_0 <= {st0_sum_expr};")
    for j in range(1, m):
        for u in range(sub_chunks):
            k = j * sub_chunks + u
            lines.append(f"        pa_sr_{k}_d0 <= pa_sum0_{k};")
            lines.append(f"        pa_gr_{k}_d0 <= pa_g0_{k};")
            if pipe_prop:
                lines.append(f"        pa_pr_{k}_d0 <= pa_p0_{k};")
    lines.append("    end")
    lines.append("end")

    # Deferred stage-0 sum fixup at stage 1 (en-gated by pa_en[0]).
    if eff_defer:
        lines.append(f"reg pa_gr0_fix_d0;")
        lines.append(f"always @(posedge {clk}, negedge {rst_n}) begin")
        lines.append(f"    if (!{rst_n}) pa_gr0_fix_d0 <= 1'b0;")
        lines.append(f"    else if ({i_en}) pa_gr0_fix_d0 <= pa_g0_0;")
        lines.append("end")
        s0_parts = ["pa_sr_0_d0"]
        d_ci = "pa_gr0_fix_d0"
        for u in range(1, sub_chunks):
            pr = f"pa_pr_{u}_d0" if pipe_prop else f"pa_pc0_{u}"
            if not pipe_prop:
                lines.append(f"wire {pr} = &pa_sr_{u}_d0;")
            sw, cow = _emit_chunk_fixup(
                lines, f"pa_fd0_{u}", f"pa_sr_{u}_d0", f"pa_gr_{u}_d0", pr,
                d_ci, cw, fixup=fixup, use_xor_co=use_xor_co,
            )
            s0_parts.append(sw)
            d_ci = cow
        lines.append(f"always @(posedge {clk}, negedge {rst_n}) begin")
        lines.append(f"    if (!{rst_n}) pa_s_0 <= {stg_w}'d0;")
        lines.append(f"    else if (pa_en[0]) pa_s_0 <= {{{', '.join(reversed(s0_parts))}}};")
        lines.append("end")

    # Free-shift delay lines for raw chunks (d0 -> d1 -> ... -> d{j-1}) and aligned stage sums.
    has_free_shift = (m >= 2)
    if has_free_shift:
        lines.append(f"always @(posedge {clk}, negedge {rst_n}) begin")
        lines.append(f"    if (!{rst_n}) begin")
        for j in range(1, m):
            for u in range(sub_chunks):
                k = j * sub_chunks + u
                for t in range(1, j):
                    lines.append(f"        pa_sr_{k}_d{t} <= {cw}'d0;")
                    lines.append(f"        pa_gr_{k}_d{t} <= 1'b0;")
                    if pipe_prop:
                        lines.append(f"        pa_pr_{k}_d{t} <= 1'b0;")
        for j in range(m - 1):
            taps = sd0_taps if j == 0 else (m - 1 - j)
            for t in range(taps):
                lines.append(f"        pa_sd_{j}_d{t} <= {stg_w}'d0;")
        lines.append("    end else begin")
        for j in range(1, m):
            for u in range(sub_chunks):
                k = j * sub_chunks + u
                for t in range(1, j):
                    lines.append(f"        pa_sr_{k}_d{t} <= pa_sr_{k}_d{t-1};")
                    lines.append(f"        pa_gr_{k}_d{t} <= pa_gr_{k}_d{t-1};")
                    if pipe_prop:
                        lines.append(f"        pa_pr_{k}_d{t} <= pa_pr_{k}_d{t-1};")
        for j in range(m - 1):
            taps = sd0_taps if j == 0 else (m - 1 - j)
            for t in range(taps):
                src_s = f"pa_s_{j}" if t == 0 else f"pa_sd_{j}_d{t-1}"
                lines.append(f"        pa_sd_{j}_d{t} <= {src_s};")
        lines.append("    end")
        lines.append("end")

    # Late carry-fixup stages j = 1..M-1 (en-gated by pa_en[j-1]).
    for j in range(1, m):
        ci = f"pa_c_{j-1}"
        s_parts = []
        for u in range(sub_chunks):
            k = j * sub_chunks + u
            sr = f"pa_sr_{k}_d{j-1}"
            gr = f"pa_gr_{k}_d{j-1}"
            if pipe_prop:
                pr = f"pa_pr_{k}_d{j-1}"
            else:
                pr = f"pa_pc_{k}"
                lines.append(f"wire {pr} = &{sr};")
            sw, cow = _emit_chunk_fixup(
                lines, f"pa_f{j}_{u}", sr, gr, pr, ci, cw, fixup=fixup, use_xor_co=use_xor_co
            )
            s_parts.append(sw)
            ci = cow
        sj_expr = "{" + ", ".join(reversed(s_parts)) + "}"
        lines.append(f"always @(posedge {clk}, negedge {rst_n}) begin")
        lines.append(f"    if (!{rst_n}) begin")
        lines.append(f"        pa_c_{j} <= 1'b0;")
        lines.append(f"        pa_s_{j} <= {stg_w}'d0;")
        lines.append(f"    end else if (pa_en[{j-1}]) begin")
        lines.append(f"        pa_c_{j} <= {ci};")
        lines.append(f"        pa_s_{j} <= {sj_expr};")
        lines.append("    end")
        lines.append("end")

    out_parts = [f"pa_c_{m-1}", f"pa_s_{m-1}"]
    for j in range(m - 2, -1, -1):
        taps = sd0_taps if j == 0 else (m - 1 - j)
        out_parts.append(f"pa_s_{j}" if taps == 0 else f"pa_sd_{j}_d{taps - 1}")
    lines.append(f"assign {res_port} = {{{', '.join(out_parts)}}};")

    body = "\n".join("    " + ln for ln in lines)
    if not spec.parameters:
        return f"{spec.header}\n{spec.declarations}\n{body}\nendmodule\n"
    internal = f"{top}__mapped"
    emitted = _emit_inline_generate_netlist(
        original_source, spec, top, internal, f"module {internal}();\n{body}\nendmodule\n"
    )
    _require(emitted is not None, "Failed to emit inline generate netlist for pipe adder")
    return emitted
