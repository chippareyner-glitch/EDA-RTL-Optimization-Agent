"""Unit tests for general rounding, combinational divider, radix-2 divider, and pipe_adder micro-knobs."""

from pathlib import Path
import shutil
import tempfile
import unittest

from src.optimizer.comb_div_opt import generate_comb_div_candidate
from src.optimizer.pipe_adder import generate_pipe_adder_candidate
from src.optimizer.radix_div_opt import generate_radix_div_candidate, verify_radix_div_equivalence
from src.optimizer.round_opt import generate_round_candidate
from src.tools.formal_checker import FormalChecker
from src.utils.verilog_helper import interface


CASES_ROOT = Path(__file__).resolve().parents[2] / "opti_demo_repo" / "opti_demo-main" / "case"


def _make_round(width: int = 16, *, parametric: bool = True) -> str:
    hdr = (
        f"module rnd_test #(\n    parameter DAT_WIDTH = {width}\n) (\n"
        "    input wire [DAT_WIDTH-1:0]  abs_value_i,\n"
        if parametric
        else "module rnd_test (\n    input wire " + f"[{width-1}:0] abs_value_i,\n"
    )
    out_bus = "[DAT_WIDTH-1:0]" if parametric else f"[{width-1}:0]"
    return f"""{hdr}    input wire                  sign_i,
    input wire [1:0]            round_sticky_bits_i,
    input wire [2:0]            rnd_mode_i,
    input wire                  effective_subtraction_i,
    output wire {out_bus} abs_rounded_o,
    output wire                 sign_o,
    output wire                 exact_zero_o
);
    localparam FRM_RNE = 3'b000;
    localparam FRM_RTZ = 3'b001;
    localparam FRM_RDN = 3'b010;
    localparam FRM_RUP = 3'b011;
    localparam FRM_RMM = 3'b100;
    reg round_up;
    always @(*) begin
        case (rnd_mode_i)
            FRM_RNE:
                case (round_sticky_bits_i)
                    2'b00, 2'b01: round_up = 1'b0;
                    2'b10: round_up = abs_value_i[0];
                    2'b11: round_up = 1'b1;
                endcase
            FRM_RTZ: round_up = 1'b0;
            FRM_RDN: round_up = (| round_sticky_bits_i) & sign_i;
            FRM_RUP: round_up = (| round_sticky_bits_i) & ~sign_i;
            FRM_RMM: round_up = round_sticky_bits_i[1];
            default: round_up = 1'bx;
        endcase
    end
    assign abs_rounded_o = abs_value_i + round_up;
    assign exact_zero_o = (abs_value_i == 0) && (round_sticky_bits_i == 0);
    assign sign_o = (exact_zero_o && effective_subtraction_i) ? (rnd_mode_i == FRM_RDN) : sign_i;
endmodule
"""


def _make_comb_div(wa: int = 8, wb: int = 4) -> str:
    ns = wa - wb + 1
    lines = [
        f"module cdiv_test(input logic [{wa-1}:0] A, input logic [{wb-1}:0] B, output logic [{wa-1}:0] result, output logic [{wa-1}:0] odd);",
        f"    logic [{wa-1}:0] a_reg; logic [{wb-1}:0] b_reg; logic [{wb-1}:0] initial_remainder;",
        f"    logic initial_gt; logic [0:0] q{ns-1}; logic [{wb-1}:0] remainder0;",
        f"    logic b_nonzero; logic [{ns-1}:0] quotient{ns};",
    ]
    for s in range(ns - 2, -1, -1):
        lines.append(f"    logic [{wb}:0] candidate{s}; logic gt{s}; logic [0:0] q{s}; logic [{wb-1}:0] remainder{s if s > 0 else '_final'};")
    lines.extend([
        f"    assign result = ((b_nonzero) ? ({wa}'($unsigned(quotient{ns}))) : ({wa}'d0));",
        f"    assign odd = ((b_nonzero) ? ({wa}'($unsigned(remainder_final))) : ({wa}'d0));",
        "    assign a_reg = A; assign b_reg = B;",
        f"    assign initial_remainder = a_reg[{wa-1}:{wa-wb}];",
        "    assign initial_gt = ((initial_remainder) < (b_reg));",
        f"    assign q{ns-1} = ((((b_reg) < (initial_remainder))) ? (1'd1) : (1'd0));",
        "    assign remainder0 = ((((b_reg) < (initial_remainder))) ? (((initial_remainder) - (b_reg))) : (initial_remainder));",
    ])
    prev = "remainder0"
    for s in range(ns - 2, -1, -1):
        nxt = "remainder_final" if s == 0 else f"remainder{s}"
        lines.extend([
            f"    assign candidate{s} = {{{prev}, a_reg[{s}:{s}]}};",
            f"    assign gt{s} = (({wb+1}'($unsigned(b_reg))) < (candidate{s}));",
            f"    assign q{s} = ((gt{s}) ? (1'd1) : (1'd0));",
            f"    assign {nxt} = ((gt{s}) ? ({wb}'(($unsigned(((candidate{s}) - ({wb+1}'($unsigned(b_reg)))))) >> 0)) : (candidate{s}[{wb-1}:0]));",
        ])
        prev = nxt
    q_list = ", ".join(f"q{s}" for s in range(ns - 1, -1, -1))
    lines.extend([
        f"    assign b_nonzero = ((b_reg) != ({wb}'d0));",
        f"    assign quotient{ns} = {{{q_list}}};",
        "endmodule",
    ])
    return "\n".join(lines) + "\n"


def _make_radix_div(w: int = 8) -> str:
    k = w.bit_length() - 1
    return f"""module rdiv_test(
    input wire clk, input wire rst, input wire [{w-1}:0] dividend, input wire [{w-1}:0] divisor,
    input wire sign, input wire opn_valid, output reg res_valid, input wire res_ready, output wire [{2*w-1}:0] result
);
    reg [{w-1}:0] dividend_save, divisor_save;
    reg [{2*w-1}:0] SR;
    reg [{w}:0] NEG_DIVISOR;
    wire [{w-1}:0] REMAINER = SR[{2*w-1}:{w}], QUOTIENT = SR[{w-1}:0];
    wire [{w-1}:0] divident_abs = (sign & dividend[{w-1}]) ? ~dividend + 1'b1 : dividend;
    wire [{w-1}:0] remainer = (sign & dividend_save[{w-1}]) ? ~REMAINER + 1'b1 : REMAINER;
    wire [{w-1}:0] quotient = sign & (dividend_save[{w-1}] ^ divisor_save[{w-1}]) ? ~QUOTIENT + 1'b1 : QUOTIENT;
    assign result = {{remainer, quotient}};
    wire CO; wire [{w}:0] sub_result;
    assign {{CO, sub_result}} = {{1'b0, REMAINER}} + NEG_DIVISOR;
    wire [{w}:0] mux_result = CO ? sub_result : {{1'b0, REMAINER}};
    reg [{k}:0] cnt; reg start_cnt;
    always @(posedge clk) begin
        if (rst) begin
            SR <= 0; dividend_save <= 0; divisor_save <= 0; cnt <= 0; start_cnt <= 1'b0;
        end else if (~start_cnt & opn_valid & ~res_valid) begin
            cnt <= 1; start_cnt <= 1'b1;
            dividend_save <= dividend; divisor_save <= divisor;
            SR <= {{{w-1}'b0, divident_abs, 1'b0}};
            NEG_DIVISOR <= (sign & divisor[{w-1}]) ? {{1'b1, divisor}} : ~{{1'b0, divisor}} + 1'b1;
        end else if (start_cnt) begin
            if (cnt[{k}]) begin
                cnt <= 0; start_cnt <= 1'b0;
                SR[{2*w-1}:{w}] <= mux_result[{w-1}:0];
                SR[0] <= CO;
            end else begin
                cnt <= cnt + 1;
                SR <= {{mux_result[{w-2}:0], SR[{w-1}:1], CO, 1'b0}};
            end
        end
    end
    wire data_go = res_valid & res_ready;
    always @(posedge clk) begin
        res_valid <= rst ? 1'b0 : cnt[{k}] ? 1'b1 : data_go ? 1'b0 : res_valid;
    end
endmodule
"""


@unittest.skipUnless(shutil.which("yosys"), "requires Yosys")
class Phase41ToolTests(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root = Path(t.name)

    def _prove(self, gold_src: str, cand_src: str, top: str, tag: str) -> tuple[bool, str]:
        g = self.root / f"{tag}_g.v"
        c = self.root / f"{tag}_c.v"
        g.write_text(gold_src, encoding="utf-8")
        c.write_text(cand_src, encoding="utf-8")
        return FormalChecker(timeout=45).verify(g, c, top, self.root / f"{tag}_fc")

    def test_round_opt_synthetic_override_and_x_mutation_rejected(self):
        src = _make_round(width=16, parametric=True)
        cand = generate_round_candidate(src, "rnd_test", tie_split=True, skip_taps=[6, 11], shared_lo=3, aoi_lo=9, aoi_hi=11)
        self.assertEqual(interface(src, "rnd_test").signature(), interface(cand, "rnd_test").signature())
        ok, msg = self._prove(src, cand, "rnd_test", "rnd16_def")
        self.assertTrue(ok, msg)
        # Non-default parameter override must also prove.
        ok, msg = self._prove(
            src.replace("DAT_WIDTH = 16", "DAT_WIDTH = 12"),
            cand.replace("DAT_WIDTH = 16", "DAT_WIDTH = 12"),
            "rnd_test",
            "rnd16_ovr",
        )
        self.assertTrue(ok, msg)
        # Dropping illegal-mode 1'bx mask must fail 4-state proof.
        bad = cand.replace("illegal ? 1'bx : 1'b0", "1'b0")
        ok, _ = self._prove(src, bad, "rnd_test", "rnd16_badx")
        self.assertFalse(ok)

    def test_comb_div_synthetic_and_case4(self):
        syn = _make_comb_div(wa=8, wb=4)
        cand_s = generate_comb_div_candidate(syn, "cdiv_test", split=2, keep_take=True)
        self.assertEqual(interface(syn, "cdiv_test").signature(), interface(cand_s, "cdiv_test").signature())
        ok, msg = self._prove(syn, cand_s, "cdiv_test", "cdiv_syn")
        self.assertTrue(ok, msg)
        bad_s = cand_s.replace("assign d[0] = 1'b0;", "assign d[0] = 1'b1;")
        ok, _ = self._prove(syn, bad_s, "cdiv_test", "cdiv_bad")
        self.assertFalse(ok)

        case4 = CASES_ROOT / "case4" / "rtl.v"
        src4 = case4.read_text(encoding="utf-8-sig")
        cand4 = generate_comb_div_candidate(src4, "div_16bit", split=5, keep_take=True)
        ok, msg = self._prove(src4, cand4, "div_16bit", "cdiv_c4")
        self.assertTrue(ok, msg)

    def test_radix_div_synthetic_case8_and_negative_proof(self):
        for tag, path, top in [
            ("syn", None, "rdiv_test"),
            ("c8", CASES_ROOT / "case8" / "rtl.v", "verified_radix2_div"),
        ]:
            src = _make_radix_div(8) if path is None else path.read_text(encoding="utf-8-sig")
            cand = generate_radix_div_candidate(src, top, sub_split=3, neg_split=3, keep_ctrl=True)
            self.assertEqual(interface(src, top).signature(), interface(cand, top).signature())
            ok, msg = verify_radix_div_equivalence(src, cand, top, self.root / f"rdiv_{tag}", timeout=45)
            self.assertTrue(ok, msg)

        # Negative test: inverting neg_q breaks signed quotient.
        syn = _make_radix_div(8)
        bad = generate_radix_div_candidate(syn, "rdiv_test").replace(
            "rd_neg_q <= dividend[7] ^ divisor[7];",
            "rd_neg_q <= dividend[7];",
        )
        ok, _ = verify_radix_div_equivalence(syn, bad, "rdiv_test", self.root / "rdiv_bad", timeout=45)
        self.assertFalse(ok)

    def test_pipe_adder_mux_carry_and_case2_case7(self):
        case2 = (CASES_ROOT / "case2" / "rtl.v").read_text(encoding="utf-8-sig")
        cand2 = generate_round_candidate(case2, "fp_rounding", tie_split=True, skip_taps=[8, 15], shared_lo=5, aoi_lo=13, aoi_hi=15)
        ok, msg = self._prove(case2, cand2, "fp_rounding", "rnd_c2")
        self.assertTrue(ok, msg)

        case7 = (CASES_ROOT / "case7" / "rtl.v").read_text(encoding="utf-8-sig")
        cand7 = generate_pipe_adder_candidate(
            case7, "verified_adder_64bit",
            sub_chunks=2, fixup="xor", pipe_prop=True, free_shift=True,
            skip_group=3, skip_at=6, mux_carry=True, use_g_mask=0x6E, factor_fixup_at=3,
        )
        ok, msg = self._prove(case7, cand7, "verified_adder_64bit", "pa_c7_mc")
        self.assertTrue(ok, msg)
