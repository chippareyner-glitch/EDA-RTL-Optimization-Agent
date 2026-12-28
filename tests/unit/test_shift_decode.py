"""Check recognition, independent of the public designs and their names."""

from pathlib import Path
import shutil
import tempfile
import unittest

from src.optimizer.local_rules import RTLIL_ARITH_RULES
from src.optimizer.rtlil_arith import generate_rtlil_candidate
from src.optimizer.shift_decode import shift_ports
from src.tools.formal_checker import FormalChecker
from src.utils.verilog_helper import interface

MODE = "shared-shift-decode"
HEADER = "module demo(input [7:0] value, input [2:0] index, output [7:0] dout);"
SHIFT = HEADER + "assign dout = value >> index; endmodule"


class ShiftDecodeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def rewrite(self, src, working=None, cache=None):
        return generate_rtlil_candidate(
            working or src, src, "demo", MODE, self.root / "gen", elaboration_cache=cache
        )

    def prove(self, src):
        out = self.rewrite(src)
        self.assertEqual(interface(src, "demo").signature(), interface(out, "demo").signature())
        gold, candidate = self.root / "gold.v", self.root / "candidate.v"
        gold.write_text(src)
        candidate.write_text(out)
        ok, reason = FormalChecker(timeout=45).verify(gold, candidate, "demo", self.root / "proof")
        self.assertTrue(ok, reason)

    def test_scope(self):
        self.assertEqual(RTLIL_ARITH_RULES.count(MODE), 1)
        for src in (
            SHIFT.replace("input [7", "input signed [7"),
            SHIFT.replace("[7:0]", "[0:7]"),
            SHIFT.replace("demo(", "demo #(parameter W=8)("),
            SHIFT.replace("[2:0]", "[3:0]"),
            SHIFT.replace("output", "inout"),
            SHIFT.replace("value >> index", "index == 0 ? 'x : value >> index"),
        ):
            with self.subTest(src=src), self.assertRaises(ValueError):
                shift_ports(src, "demo")

    @unittest.skipUnless(shutil.which("yosys"), "requires Yosys")
    def test_wide_operator_and_port_collision(self):
        self.prove(
            SHIFT.replace("[7:0]", "[31:0]").replace("[2:0]", "[4:0]").replace("value", "_sd_d1")
        )

    @unittest.skipUnless(shutil.which("yosys"), "requires Yosys")
    def test_non_ansi_unordered_stages(self):
        self.prove("""
            module demo(sel, q, v);
            input [2:0] sel;
            output [7:0] q;
            input [7:0] v;
            wire [7:0] a = sel[2] ? {4'b0,v[7:4]} : v;
            wire [7:0] b = sel[0] ? {1'b0,a[7:1]} : a;
            assign q = sel[1] ? {2'b0,b[7:2]} : b;
            endmodule
        """)

    @unittest.skipUnless(shutil.which("yosys"), "requires Yosys")
    def test_wiring_and_original_graph(self):
        cache = {}
        self.assertIn("_sd_", self.rewrite(SHIFT, cache=cache))
        for expr in (
            "value << index",
            "value >> {index[1:0],index[2]}",
            "index[2] ? {value[3:0],value[7:4]} : value",
            "index[0] ? {1'b1,value[7:1]} : value",
        ):
            with self.subTest(expr=expr), self.assertRaises(ValueError):
                self.rewrite(SHIFT.replace("value >> index", expr), SHIFT, cache)
        # A single wrong fill bit in an otherwise valid network must also veto it.
        src = HEADER + """
            wire [7:0] s = index[0] ? {1'b0,value[7:1]} : value;
            wire [7:0] t = index[1] ? {2'b00,s[7:2]} : s;
            assign dout = index[2] ? {4'b0001,t[7:4]} : t;
            endmodule
        """
        with self.assertRaises(ValueError):
            self.rewrite(src, SHIFT, cache)
