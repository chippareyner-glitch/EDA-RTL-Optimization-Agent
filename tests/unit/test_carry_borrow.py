"""Check the conditional arithmetic transform on synthetic data paths."""

from pathlib import Path
import shutil
import tempfile
import unittest

from src.optimizer.local_rules import RTLIL_ARITH_RULES
from src.optimizer.rtlil_arith import generate_rtlil_candidate
from src.tools.formal_checker import FormalChecker
from src.utils.verilog_helper import interface

RULE = "share-carry-borrow"


def circuit(bits, *, parametric=False, suppress=True):
    parameter = f" #(parameter COUNT = {bits})" if parametric else ""
    n = "COUNT" if parametric else str(bits)
    flag = "greater ? m : n"
    if suppress:
        flag = "same ? m : ((|sum) & (greater ? m : n))"
    return f"""module datapath{parameter}(output [{n}-1:0] value, input [{n}-1:0] rhs, lhs);
wire [{n}-2:0] x=lhs[{n}-2:0], y=rhs[{n}-2:0];
wire m=lhs[{n}-1], n=rhs[{n}-1];
wire same = m ~^ n, greater = y < x;
wire [{n}-2:0] sum=x+y, diff=x-y;
assign value = {{ {flag}, same ? diff : sum }};
endmodule
"""


@unittest.skipUnless(shutil.which("yosys"), "requires Yosys")
class CarryBorrowTests(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.work = Path(t.name)

    def rewrite(self, source, working=None):
        return generate_rtlil_candidate(working or source, source, "datapath", RULE, self.work / "gen")

    def prove(self, src, candidate, tag):
        gold = self.work / "reference.v"
        opt = self.work / "candidate.v"
        gold.write_text(src)
        opt.write_text(candidate)
        ok, msg = FormalChecker(timeout=45).verify(gold, opt, "datapath", self.work / tag)
        self.assertTrue(ok, msg)

    def test_operands_and_zero_sign(self):
        self.assertEqual(RTLIL_ARITH_RULES.count(RULE), 1)
        for w, suppress in [(5, False), (8, True), (17, False), (24, True)]:
            with self.subTest(w=w):
                source = circuit(w, suppress=suppress)
                candidate = self.rewrite(source)
                self.assertEqual(
                    interface(source, "datapath").signature(),
                    interface(candidate, "datapath").signature(),
                )
                self.prove(source, candidate, f"proof_{w}")

    def test_parallel_borrow(self):
        rule = "share-borrow-compare"
        self.assertEqual(RTLIL_ARITH_RULES.count(rule), 1)
        for width, clear in [(6, False), (8, True), (19, True)]:
            source = circuit(width, suppress=clear, parametric=True)
            candidate = generate_rtlil_candidate(
                source, source, "datapath", rule, self.work / "parallel"
            )
            self.assertIn("cb_diff", candidate)
            self.prove(source, candidate, f"parallel_{width}")

    def test_short_and_mapped_bypass(self):
        for mode in ("short-carry-bypass", "map-carry-bypass"):
            self.assertEqual(RTLIL_ARITH_RULES.count(mode), 1)
            for width, clear in ((9, False), (18, True)):
                src = circuit(width, parametric=True, suppress=clear)
                tag = f"{mode}_{width}"
                opt = generate_rtlil_candidate(src, src, "datapath", mode, self.work / tag)
                self.prove(src, opt, "proof_" + tag)
                self.prove(
                    src.replace(f"COUNT = {width}", "COUNT = 11"),
                    opt.replace(f"COUNT = {width}", "COUNT = 11"),
                    "override_" + tag,
                )
            unsupported = src.replace("y < x", "y <= x")
            with self.assertRaises(ValueError):
                generate_rtlil_candidate(src, unsupported, "datapath", mode, self.work / "reject")

    def test_override_retains_original_logic(self):
        source = circuit(16, parametric=True)
        candidate = self.rewrite(source)
        self.assertIn("__eda_gold", candidate)
        self.prove(source, candidate, "proof_default")
        self.prove(
            source.replace("COUNT = 16", "COUNT = 11"),
            candidate.replace("COUNT = 16", "COUNT = 11"),
            "proof_override",
        )

    def test_reject_wrong_equations_even_after_prior_rewrite(self):
        src = circuit(16)
        for original, replaced in [
            ("y < x", "y <= x"),
            ("x-y", "y-x"),
            ("same ? diff : sum", "same ? sum : diff"),
            ("(|sum)", "(|diff)"),
            ("(|sum)", "(~|sum)"),
            ("x+y", "x+1'b1"),
            ("x-y", "x+~y"),
            ("wire m=", "wire unused = 1'sb?, m="),
            ("wire m=", "wire unused = 1'bz, m="),
            ("same ? m", "same ? 1'bx"),
            ("greater ? m : n", "greater ? n : m"),
        ]:
            with self.subTest(replaced=replaced), self.assertRaises(ValueError):
                self.rewrite(src.replace(original, replaced), src)
