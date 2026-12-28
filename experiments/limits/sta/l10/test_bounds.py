"""Portable remainder lemma, concrete reset counterexample and routing checks."""

import json
from pathlib import Path
import tempfile
import unittest
import subprocess
import shutil

from final10 import RESULTS, STA, PROFILE, ARCHIVE, final4
from prove_radix import run_yosys, GOLD
from final6 import render

# Prove the two-state arithmetic lemma separately. The state miter proves that
# the divider actually establishes this invariant, including unknown inputs
# to the internal carry logic on the first idle cycle after reset.
LEMMA = """module step #(parameter W=8)
(input [W-1:0] r, d, input incoming, output bad);
wire [W-1:0] neg = -d;
wire [W:0] sub = {1'b0,r} + {1'b0,neg};
wire take = sub[W];
wire [W-1:0] reduced = take ? sub[W-1:0] : r;
wire [W-1:0] shifted = {reduced[W-2:0], incoming};
wire [W:0] bound = {d,1'b0};
wire active_ok = !d || r < bound;
wire idle_ok = !d || r < d;
wire [W-1:0] loaded = {{(W-1){1'b0}}, incoming};
assign bad = (d != 0 && loaded >= bound) ||
             (idle_ok && take) ||
             (active_ok && (take && reduced[W-1])) ||
             (active_ok && d != 0 && (reduced >= d || shifted >= bound)) ||
             (active_ok && (take != (d != 0 && r >= d)));
endmodule
"""

IDLE = """module tb;
reg clk=0, rst=1;
wire [15:0] result;
wire valid;
verified_radix2_div dut(clk,rst,8'd0,8'd0,1'b0,1'b0,valid,1'b0,result);
initial begin
    #1 clk=1;
    #1 clk=0; rst=0;
    #1 clk=1;
    #1 $display("%b %b",valid,result);
    $finish;
end
endmodule
"""


class BoundTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("yosys"), "requires Yosys")
    def test_general_step(self):
        for width in (2, 4, 8, 12, 16, 24, 32, 64):
            with self.subTest(width=width), tempfile.TemporaryDirectory() as d:
                (Path(d) / "step.v").write_text(LEMMA)
                script = f"""read_verilog -sv step.v
chparam -set W {width} step
prep -top step
sat -verify -prove bad 0 -show-ports
"""
                self.assertIn("SUCCESS!", run_yosys(script, d, timeout=30))

    def test_strict_comparison_excluded(self):
        # In a strict nine-bit trial a prefix equal to D is left untouched.
        # The next shift can reach 2D and a successful difference can keep its MSB.
        d = 128
        prefix = d
        shifted = prefix << 1
        self.assertGreater(shifted, d)
        self.assertEqual(shifted - d, 128)

    def test_unguarded_carry(self):
        for row in final4.read(ARCHIVE):
            if row["family"] in ("tailbound8", "bitwrite8"):
                index = 0 if row["family"] == "tailbound8" else 2
                self.assertEqual(row["params"][index] & 3, 3)

    @unittest.skipUnless(shutil.which("iverilog") and shutil.which("vvp"), "requires Icarus")
    def test_idle_after_reset(self):
        def observed(source):
            with tempfile.TemporaryDirectory() as d:
                p = Path(d)
                (p / "tb.v").write_text(source + "\n" + IDLE)
                subprocess.run(
                    ["iverilog", "-g2012", "-s", "tb", "-o", "sim", "tb.v"], cwd=p, check=True
                )
                return subprocess.check_output(["vvp", "sim"], cwd=p, text=True).splitlines()[0]

        reference = observed((GOLD / "case8/rtl.v").read_text())
        self.assertEqual(reference, "0 0000000000000000")
        self.assertEqual(observed((STA / PROFILE / "case8.v").read_text()), reference)
        for bad in json.loads((RESULTS / "l10_rejected.json").read_text()):
            src = render(dict(bad, hash=bad["candidate"]), ("tailbound8", "bitwrite8"))
            self.assertIn("x", observed(src))
