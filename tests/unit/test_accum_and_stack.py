"""Unit tests for general multi-cycle gated accumulator and shallow LIFO stack optimizers."""

from pathlib import Path
import shutil
import tempfile
import unittest

from src.optimizer.accum_opt import generate_accum_candidate
from src.optimizer.stack_opt import generate_stack_candidate, verify_stack_equivalence
from src.tools.formal_checker import FormalChecker
from src.utils.verilog_helper import interface


CASES_ROOT = Path(__file__).resolve().parents[2] / "opti_demo_repo" / "opti_demo-main" / "case"


def _make_accum(w_in: int = 12) -> str:
    w_out = w_in + 2
    return f"""module acc_test(
    input clk,
    input rst_n,
    input [{w_in-1}:0] data_in,
    input valid_in,
    output reg valid_out,
    output reg [{w_out-1}:0] data_out
);
    reg [1:0] count;
    wire ready_add;
    wire end_cnt;
    assign ready_add = !valid_out | valid_in;
    assign end_cnt = ready_add && (count == 'd3);
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            valid_out <= 0;
        end else if (end_cnt) begin
            valid_out <= 1;
        end else begin
            valid_out <= 0;
        end
    end
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            count <= 0;
        end else if (end_cnt) begin
            count <= 0;
        end else if (ready_add) begin
            count <= count + 1;
        end
    end
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            data_out <= 0;
        end else if (ready_add && count == 0) begin
            data_out <= data_in;
        end else if (ready_add) begin
            data_out <= data_out + data_in;
        end
    end
endmodule
"""


def _make_stack(w: int = 8, depth: int = 4) -> str:
    k = depth.bit_length() - 1
    assert (1 << k) == depth
    return f"""module lifo_test(
    input [{w-1}:0] dataIn,
    input RW,
    input EN,
    input Rst,
    input Clk,
    output reg EMPTY,
    output reg FULL,
    output reg [{w-1}:0] dataOut
);
    reg [{w-1}:0] stack_mem[0:{depth-1}];
    reg [{k}:0] SP;
    integer i;
    always @(posedge Clk) begin
        if (EN == 0) begin
        end else begin
            if (Rst == 1) begin
                SP = {k+1}'d{depth};
                EMPTY = SP[{k}];
                dataOut = 0;
                for (i = 0; i < {depth}; i = i + 1) begin
                    stack_mem[i] = 0;
                end
            end else if (Rst == 0) begin
                FULL = SP ? 0 : 1;
                EMPTY = SP[{k}];
                dataOut = {w}'hx;
                if (FULL == 1'b0 && RW == 1'b0) begin
                    SP = SP - 1'b1;
                    FULL = SP ? 0 : 1;
                    EMPTY = SP[{k}];
                    stack_mem[SP] = dataIn;
                end else if (EMPTY == 1'b0 && RW == 1'b1) begin
                    dataOut = stack_mem[SP];
                    stack_mem[SP] = 0;
                    SP = SP + 1;
                    FULL = SP ? 0 : 1;
                    EMPTY = SP[{k}];
                end
            end
        end
    end
endmodule
"""


@unittest.skipUnless(shutil.which("yosys"), "requires Yosys")
class AccumAndStackTests(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root = Path(t.name)

    def _prove_formal(self, gold_src: str, cand_src: str, top: str, tag: str) -> tuple[bool, str]:
        g = self.root / f"{tag}_g.v"
        c = self.root / f"{tag}_c.v"
        g.write_text(gold_src, encoding="utf-8")
        c.write_text(cand_src, encoding="utf-8")
        return FormalChecker(timeout=45).verify(g, c, top, self.root / f"{tag}_fc")

    def test_accum_synthetic_w12_and_bad_mutation_rejected(self):
        src = _make_accum(w_in=12)
        for ug, sg, mask, hsx in [(True, 3, 0x21, True), (False, 0, 0x0, False)]:
            with self.subTest(ug=ug, sg=sg, mask=mask, hsx=hsx):
                cand = generate_accum_candidate(
                    src, "acc_test", ungated_p=ug, skip_group=sg, neg_g_mask=mask, half_sum_xor=hsx
                )
                self.assertEqual(interface(src, "acc_test").signature(), interface(cand, "acc_test").signature())
                ok, msg = self._prove_formal(src, cand, "acc_test", f"acc12_{int(ug)}_{sg}_{int(hsx)}")
                self.assertTrue(ok, msg)

        broken = generate_accum_candidate(src, "acc_test").replace("assign ac_c[1] = ac_g[0];", "assign ac_c[1] = 1'b0;")
        ok, _ = self._prove_formal(src, broken, "acc_test", "acc12_bad")
        self.assertFalse(ok)

    def test_accum_case5_and_rejects_invalid_rtl(self):
        case5 = CASES_ROOT / "case5" / "rtl.v"
        if not case5.is_file():
            self.skipTest("case5 fixture unavailable")
        src = case5.read_text(encoding="utf-8-sig")
        cand = generate_accum_candidate(src, "verified_accu", ungated_p=True, skip_group=3, neg_g_mask=0x21, half_sum_xor=True)
        self.assertEqual(interface(src, "verified_accu").signature(), interface(cand, "verified_accu").signature())
        ok, msg = self._prove_formal(src, cand, "verified_accu", "acc_case5")
        self.assertTrue(ok, msg)

        cand_agp = generate_accum_candidate(src, "verified_accu", ungated_p=True, skip_group=3, neg_g_mask=0x21, half_sum_xor=True, absorb_gp=True)
        ok, msg = self._prove_formal(src, cand_agp, "verified_accu", "acc_case5_agp")
        self.assertTrue(ok, msg)

        with self.assertRaises(ValueError):
            generate_accum_candidate("module verified_accu(input a, output y); assign y = a; endmodule", "verified_accu")
        with self.assertRaises(ValueError):
            generate_accum_candidate(src, "verified_accu", skip_group=5)

    def test_stack_synthetic_d4_d8_and_negative_proofs(self):
        for w, depth, inv_mask, dpc in [(8, 4, 0b0101, True), (6, 8, 0b10101010, True), (4, 4, 0b0000, False)]:
            with self.subTest(w=w, depth=depth, inv_mask=inv_mask, dpc=dpc):
                src = _make_stack(w=w, depth=depth)
                cand = generate_stack_candidate(src, "lifo_test", inv_mask=inv_mask, drop_pop_clear=dpc)
                self.assertEqual(interface(src, "lifo_test").signature(), interface(cand, "lifo_test").signature())
                ok, msg = verify_stack_equivalence(
                    src, cand, "lifo_test", self.root / f"stk_{w}_{depth}_{int(dpc)}", timeout=45
                )
                self.assertTrue(ok, msg)

        # Negative test 1: clearing FULL on Rst violates gold behavior (gold holds FULL on Rst).
        src4 = _make_stack(w=4, depth=4)
        bad_full = generate_stack_candidate(src4, "lifo_test").replace(
            "if (EN && !Rst) FULL <= so_next_full;",
            "if (EN) FULL <= Rst ? 1'b0 : so_next_full;",
        )
        ok, _ = verify_stack_equivalence(src4, bad_full, "lifo_test", self.root / "stk_bad_full", timeout=45)
        self.assertFalse(ok)

        # Negative test 2: dropping invalid-read X mask violates 4-state equivalence.
        bad_x = generate_stack_candidate(src4, "lifo_test").replace(
            "assign dataOut = so_read_valid ? so_word : 4'hx;",
            "assign dataOut = so_word;",
        )
        ok, _ = verify_stack_equivalence(src4, bad_x, "lifo_test", self.root / "stk_bad_x", timeout=45)
        self.assertFalse(ok)

    def test_stack_case6_and_rejects_invalid_rtl(self):
        case6 = CASES_ROOT / "case6" / "rtl.v"
        if not case6.is_file():
            self.skipTest("case6 fixture unavailable")
        src = case6.read_text(encoding="utf-8-sig")
        for inv_mask, dpc in [(0b1011, True), (0b1111, True)]:
            with self.subTest(inv_mask=inv_mask, dpc=dpc):
                cand = generate_stack_candidate(src, "LIFObuffer", inv_mask=inv_mask, drop_pop_clear=dpc)
                self.assertEqual(interface(src, "LIFObuffer").signature(), interface(cand, "LIFObuffer").signature())
                ok, msg = verify_stack_equivalence(
                    src, cand, "LIFObuffer", self.root / f"stk_c6_{inv_mask:x}_{int(dpc)}", timeout=45
                )
                self.assertTrue(ok, msg)

        with self.assertRaises(ValueError):
            generate_stack_candidate("module LIFObuffer(input a, output y); assign y = a; endmodule", "LIFObuffer")
