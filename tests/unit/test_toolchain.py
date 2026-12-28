"""Regression checks for proof/trace acceptance and mapped cell metrics."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from src.optimizer.rtlil_arith import generate_rtlil_candidate
from src.tools.equiv_checker import EquivalenceChecker, VCDParser
from src.tools.formal_checker import FormalChecker, output_ports
from src.tools.synth_evaluator import SynthEvaluator, mapped_depth
from src.tools.yosys_runner import find_yosys


class TraceTests(unittest.TestCase):
    def test_four_state_comparison_and_coverage(self):
        samples = {"y": [(0, "xx"), (3, "01"), (5, "xz")]}
        redundant = {"y": [(0, "xx"), (3, "01"), (4, "01"), (5, "xz")]}
        self.assertTrue(VCDParser.compare(samples, redundant, ["y"])[0])
        self.assertFalse(VCDParser.compare(samples, {"y": [(0, "xx")]}, ["y"])[0])
        self.assertFalse(VCDParser.compare(samples, {"y": [(0, "zz")]}, ["y"])[0])
        self.assertFalse(VCDParser.compare(samples, {}, ["y"])[0])
        self.assertFalse(VCDParser.compare(samples, samples, [])[0])
        unknown = {"y": [(0, "xx")]}
        self.assertFalse(VCDParser.compare(unknown, unknown, ["y"])[0])

    def test_aliased_identifier_and_shadowed_child_scope(self):
        wave = """$scope module tb $end
$scope module dut $end
$var wire 4 Q result $end
$var wire 4 Q alias $end
$scope module component $end
$var wire 4 A result $end
$upscope $end
$upscope $end
$upscope $end
$enddefinitions $end
#0
bx Q
b1 A
#2
b10 Q
#8
"""
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "wave.vcd"
            path.write_text(wave)
            trace = VCDParser.parse(path)
        self.assertEqual(trace["result"], [(0, "xxxx"), (2, "0010")])
        self.assertEqual(trace["alias"], trace["result"])
        self.assertEqual(trace.end_time, 8)

    def test_parameter_port_direction_and_empty_signature(self):
        declaration = "module f #(parameter W=4)(input [W-1:0] a, output [W-1:0] y); endmodule"
        with tempfile.TemporaryDirectory() as tmp:
            gold, opt = Path(tmp) / "a.v", Path(tmp) / "b.v"
            gold.write_text(declaration)
            for candidate in (declaration.replace("W=4", "W=5"),
                              declaration.replace("output", "input"),
                              declaration.replace("output [W-1:0]", "output signed [W-1:0]")):
                opt.write_text(candidate)
                with self.assertRaises(ValueError):
                    output_ports(gold, opt, "f")
            gold.write_text("module f(input a); endmodule")
            with self.assertRaises(ValueError):
                output_ports(gold, gold, "f")

    def test_register_boundary_in_mapped_depth(self):
        def cell(kind, src, dst):
            return {"type": kind, "port_directions": {"A":"input", "Y":"output"},
                    "connections": {"A":[src], "Y":[dst]}}
        module = {"cells":{"c1":cell("INV", 1, 2), "r":cell("DFF", 2, 3),
                           "c2":cell("INV", 3, 4), "c3":cell("INV", 4, 5)}}
        self.assertEqual(mapped_depth(module, {"INV":False, "DFF":True}), 2)
        module["cells"]["c2"] = cell("INV", 5, 4)
        with self.assertRaises(RuntimeError):
            mapped_depth(module, {"INV":False, "DFF":True})


class ToolExecutionTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name)
        self.gold = self.work / "gold.v"
        self.opt = self.work / "opt.v"

    def require_yosys(self):
        try:
            find_yosys()
        except RuntimeError as exc:
            self.skipTest(str(exc))

    @unittest.skipUnless(shutil.which(os.environ.get("IVERILOG_BIN", "iverilog")) and
                         shutil.which(os.environ.get("VVP_BIN", "vvp")), "Icarus not installed")
    def test_native_multiplier_preserves_four_state_and_reuses_elaboration(self):
        self.require_yosys()
        source = """module f(input [2:0] x, input [1:0] k, output [4:0] result);
    wire [4:0] row0 = {3'b0, (k & {2{x[0]}})};
    wire [4:0] row1 = {2'b0, (k & {2{x[1]}}), 1'b0};
    wire [4:0] row2 = {1'b0, (k & {2{x[2]}}), 2'b0};
    assign result = (row0 + row1) + row2;
endmodule
"""
        cache = {}
        for folder in ("first", "repeat"):
            candidate = generate_rtlil_candidate(
                source, source, "f", "native-multiplier", self.work / folder,
                elaboration_cache=cache,
            )
        self.assertEqual(1, len(cache))
        self.assertIn("Reused elaboration", (self.work / "repeat" / "elab.log").read_text())
        self.assertIn("x * k", candidate)
        wrong_shift = source.replace("{1'b0, (k & {2{x[2]}}), 2'b0}", "{2'b0, (k & {2{x[2]}}), 1'b0}")
        with self.assertRaisesRegex(ValueError, "No matching unsigned"):
            generate_rtlil_candidate(
                wrong_shift, wrong_shift, "f", "native-multiplier", self.work / "wrong_shift",
                elaboration_cache=cache,
            )
        self.assertEqual(2, len(cache))

        self.gold.write_text(source)
        self.opt.write_text(candidate)
        tb = self.work / "tb.v"
        tb.write_text("""module tb;
    reg [2:0] x;
    reg [1:0] k;
    wire [4:0] result;
    f dut(x, k, result);
    function automatic decode(input [1:0] value);
        case (value)
            0: decode = 1'b0;
            1: decode = 1'b1;
            2: decode = 1'bx;
            3: decode = 1'bz;
        endcase
    endfunction
    initial begin
        $dumpfile("__VCD__");
        $dumpvars(1, dut);
        for (integer n = 0; n < 1024; n = n+1) begin
            for (integer i = 0; i < 3; i = i+1) x[i] = decode(n >> (2*i));
            for (integer i = 0; i < 2; i = i+1) k[i] = decode(n >> (2*(i+3)));
            #1;
        end
        $finish;
    end
endmodule
""")
        passed, message = EquivalenceChecker().verify(self.gold, self.opt, "f", tb, self.work / "sim")
        self.assertTrue(passed, message)

    def test_unbounded_proof_rejects_bad_next_state_and_reset(self):
        self.require_yosys()
        src = ("module f(input clk, input rst, input d, output reg q); "
               "always @(posedge clk or posedge rst) if(rst) q<=0; else q<=d; endmodule")
        sync_rst = ("module f(input clk, input rst, input d, output reg q); "
                    "always @(posedge clk) if(rst) q<=0; else q<=d; endmodule")
        self.gold.write_text(src)
        checker = FormalChecker(timeout=20)
        for i, (expected, candidate) in enumerate(((True, src), (False, src.replace("q<=d", "q<=~d")),
                                                   (False, src.replace("q<=0", "q<=1")),
                                                   (False, sync_rst))):
            self.opt.write_text(candidate)
            passed, message = checker.verify(self.gold, self.opt, "f", self.work / str(i))
            self.assertEqual(passed, expected, message)

    def test_four_state_formal_soundness(self):
        self.require_yosys()
        gold_x = "module f(input a, output y); assign y = a ? 1'b1 : 1'bx; endmodule"
        self.gold.write_text(gold_x)
        checker = FormalChecker(timeout=15)
        # Squashing gold 'x' to '0' must fail strict 4-state proof
        self.opt.write_text("module f(input a, output y); assign y = a; endmodule")
        self.assertFalse(checker.verify(self.gold, self.opt, "f", self.work / "x_to_0")[0])
        # Preserving 'x' via equivalent mux must pass
        self.opt.write_text("module f(input a, output y); assign y = (~a) ? 1'bx : 1'b1; endmodule")
        self.assertTrue(checker.verify(self.gold, self.opt, "f", self.work / "x_keep")[0])

    def test_mapped_area_and_wire_only_design(self):
        self.require_yosys()
        for i, expression in enumerate(("a", "a & b")):
            self.gold.write_text(f"module f(input a, b, output y); assign y={expression}; endmodule")
            metrics = SynthEvaluator().evaluate(self.gold, "f", self.work / str(i))
            self.assertEqual(metrics.depth, i)
            self.assertEqual(metrics.area > 0, bool(i))
            self.assertIsNotNone(metrics.delay_ps)
            self.assertEqual(metrics.delay_ps > 0, bool(i))
            timing = json.loads((self.work / str(i) / "timing_summary.json").read_text(encoding="utf-8"))
            self.assertEqual(metrics.delay_ps, timing["delay_ps"])

    def test_register_before_and_after_sum(self):
        self.require_yosys()
        header = "module f(input clk, input rst, input [3:0] a,b, output [4:0] y);"
        self.gold.write_text(header + """
            reg [3:0] x,z;
            always @(posedge clk or posedge rst)
                if (rst) begin x<=0; z<=0; end else begin x<=a; z<=b; end
            assign y=x+z; endmodule""")
        rtl = header + """
            reg [4:0] sum;
            always @(posedge clk or posedge rst) if (rst) sum<=0; else sum<=a+b;
            assign y=sum; endmodule"""
        for i, candidate in enumerate((rtl, rtl.replace("sum<=0", "sum<=1"))):
            self.opt.write_text(candidate)
            work = self.work / str(i)
            passed, message = FormalChecker(timeout=15).verify(self.gold, self.opt, "f", work)
            self.assertEqual(passed, i == 0, message)
            self.assertTrue((work / "observed.json").is_file())

    @unittest.skipUnless(shutil.which(os.environ.get("IVERILOG_BIN", "iverilog")) and
                         shutil.which(os.environ.get("VVP_BIN", "vvp")), "Icarus not installed")
    def test_wave_failure_and_missing_dump_after_success(self):
        src = "module f(input a, output y); assign y=a; endmodule"
        self.gold.write_text(src)
        self.opt.write_text(src)
        tb = self.work / "stim.v"
        stim = ('module tb; reg a; wire y; f dut(a,y); initial begin '
                '$dumpfile("__VCD__"); $dumpvars(1,dut); a=0; #2; a=1; #2; $finish; end endmodule')
        tb.write_text(stim)
        checker = EquivalenceChecker()
        def verify():
            return checker.verify(self.gold, self.opt, "f", tb, self.work / "sim")
        self.assertTrue(verify()[0])
        self.opt.write_text(src.replace("y=a", "y=1'bx"))
        passed, message = verify()
        self.assertFalse(passed)
        self.assertIn("mismatch", message)
        self.assertIn("inputs@0: a=0", message)
        tb.write_text(stim.replace('$dumpfile("__VCD__"); $dumpvars(1,dut);', ""))
        passed, message = verify()
        self.assertFalse(passed)
        self.assertIn("missing waveform", message)

    def test_exhaustive_witness_shows_differing_bit_and_unknown(self):
        self.require_yosys()
        for expr, expected in [("a", "1"), ("a ? 1'bx : 1'b0", "x")]:
            with self.subTest(expr=expr):
                template = "module f(input a, output y); assign y = {}; endmodule"
                self.gold.write_text(template.format(expr))
                self.opt.write_text(template.format("1'b0"))
                ok, msg = FormalChecker(timeout=15).verify(
                    self.gold, self.opt, "f", self.work / f"witness_{expected}"
                )
                self.assertFalse(ok)
                self.assertIn("a=1'b1", msg)
                # Yosys versions use either the exhaustive or the SAT proof path.
                self.assertRegex(msg, rf"gold=(?:1'b)?{expected}(?:, | vs )opt=(?:1'b)?0\b")

    def test_sat_counterexample_witness_reports_inputs_and_outputs(self):
        self.require_yosys()
        gold = "module f(input [1:0] a, output y, z); assign y = a[0] & a[1]; assign z = (a==2'b11) ? 1'bx : a[0]; endmodule"
        bad = "module f(input [1:0] a, output y, z); assign y = a[0] | a[1]; assign z = a[0]; endmodule"
        self.gold.write_text(gold)
        self.opt.write_text(bad)
        passed, message = FormalChecker(timeout=15).verify(self.gold, self.opt, "f", self.work / "comb_w")
        self.assertFalse(passed)
        self.assertIn("witness", message)
        self.assertIn("gold=", message)
        self.assertIn("opt=", message)

        seq_gold = ("module f(input clk, input rst, input d, output reg q); "
                    "always @(posedge clk or posedge rst) if(rst) q<=0; else q<=d; endmodule")
        seq_bad = seq_gold.replace("q<=0", "q<=1")
        self.gold.write_text(seq_gold)
        self.opt.write_text(seq_bad)
        passed, seq_msg = FormalChecker(timeout=15).verify(self.gold, self.opt, "f", self.work / "seq_w")
        self.assertFalse(passed)
        self.assertIn("witness", seq_msg)
        self.assertIn("t=", seq_msg)

    def test_dead_x_reachability_monitor_soundness_and_speedup(self):
        import json
        from src.tools.formal_checker import _prove_module_x_free
        from src.tools.yosys_runner import run_yosys

        self.require_yosys()
        traps = {
            "gold_x": "module t(input a, output y); assign y = a ? 1'b1 : 1'bx; endmodule",
            "mul_0x": "module t(input a, output [3:0] y); assign y = 4'd0 * (a ? 4'd1 : 4'bxxxx); endmodule",
            "xor_xx": "module t(input a, output y); wire x = a ? 1'bx : 1'b0; assign y = x ^ x; endmodule",
            "eqx_x": "module t(input a, output y); assign y = (a === 1'bx); endmodule",
            "undriven_x": "module t(input a, output y); wire u; assign y = a ? u : 1'b0; endmodule",
        }
        for name, src in traps.items():
            sub = self.work / f"trap_{name}"
            sub.mkdir()
            (sub / "t.v").write_text(src, encoding="utf-8")
            run_yosys("read_verilog -sv t.v\nhierarchy -top t\nproc\nflatten\nopt_clean\nwrite_json t.json", sub, name="elab")
            mod = json.loads((sub / "t.json").read_text(encoding="utf-8"))["modules"]["t"]
            self.assertFalse(_prove_module_x_free(mod, sub, "chk"), f"{name} must not pass x-free proof")

        # Synthetic dead-X module exercises the x-free monitor regardless of Yosys version.
        dead_x_mod = {
            "ports": {
                "a": {"direction": "input", "bits": [2]},
                "b": {"direction": "input", "bits": [3]},
                "y": {"direction": "output", "bits": [4]},
            },
            "cells": {
                "c_inv": {
                    "type": "$not",
                    "parameters": {"A_SIGNED": 0, "A_WIDTH": 1, "Y_WIDTH": 1},
                    "port_directions": {"A": "input", "Y": "output"},
                    "connections": {"A": [2], "Y": [5]},
                },
                "c_and": {
                    "type": "$and",
                    "parameters": {"A_SIGNED": 0, "B_SIGNED": 0, "A_WIDTH": 1, "B_WIDTH": 1, "Y_WIDTH": 1},
                    "port_directions": {"A": "input", "B": "input", "Y": "output"},
                    "connections": {"A": [2], "B": [5], "Y": [6]},
                },
                "c_mux": {
                    "type": "$mux",
                    "parameters": {"WIDTH": 1},
                    "port_directions": {"A": "input", "B": "input", "S": "input", "Y": "output"},
                    "connections": {"A": [3], "B": ["x"], "S": [6], "Y": [4]},
                },
            },
        }
        self.assertTrue(_prove_module_x_free(dead_x_mod, self.work / "deadx_syn", "chk"))

        # Dead procedural 'x' default inside mutually guarded branch is provably 2-state.
        # Newer Yosys emits dead 'x' `$procmux` bits (clearing them via dead-X monitor);
        # Yosys 0.33 folds them away before formal checking, so both proof paths are valid.
        gcd_gold = Path("benchmarks/public/gcd/gcd_v4.v")
        if gcd_gold.is_file():
            from src.tools.formal_checker import _has_undef_bits, _has_undriven_bits
            cand = generate_rtlil_candidate(
                gcd_gold.read_text(encoding="utf-8"),
                gcd_gold.read_text(encoding="utf-8"),
                "TopModule",
                "cmp-sub-all-sklansky",
                self.work / "gen_g4",
            )
            self.opt.write_text(cand, encoding="utf-8")
            fdir = self.work / "g4_formal"
            passed, msg = FormalChecker(timeout=30).verify(gcd_gold, self.opt, "TopModule", fdir)
            self.assertTrue(passed, msg)
            ref_m = json.loads((fdir / "reference.json").read_text(encoding="utf-8"))["modules"]["reference"]
            cand_m = json.loads((fdir / "candidate.json").read_text(encoding="utf-8"))["modules"]["candidate"]
            if _has_undef_bits(ref_m) or _has_undef_bits(cand_m) or _has_undriven_bits(ref_m) or _has_undriven_bits(cand_m):
                self.assertIn("dead-X eliminated", msg)
            else:
                self.assertIn("Yosys SAT proved", msg)

    def test_xsafe_deepsyn_emits_abc_rc_and_succeeds(self):
        self.require_yosys()
        src = "module f(input [3:0] a, b, output [3:0] y); assign y = (a & b) | (~a & (a ^ b)); endmodule\n"
        for mode in ("xsafe-deepsyn", "xsafe-deep-simp"):
            gen_dir = self.work / f"gen_{mode}"
            cand = generate_rtlil_candidate(src, src, "f", mode, gen_dir)
            self.assertTrue((gen_dir / "abc.rc").is_file())
            self.assertIn("compress2rs", (gen_dir / "abc.rc").read_text(encoding="utf-8"))
            self.assertTrue(cand.strip())
            emit_log = (gen_dir / "emit.log").read_text(encoding="utf-8", errors="replace")
            self.assertNotIn("Segmentation fault", emit_log)
            self.assertNotIn("cmd error", emit_log)

    def test_inline_generate_wrapper_preserves_demo_score_and_nondefault_params(self):
        self.require_yosys()
        from src.optimizer.rtlil_arith import generate_rtlil_candidate
        from src.tools.synth_evaluator import DemoEvaluator
        from src.utils.verilog_helper import interface

        src = (
            "module p_add #(parameter W = 8) (input clk, input rst, "
            "input [W-1:0] a, b, output reg [W-1:0] y);\n"
            "  always @(posedge clk or posedge rst) begin\n"
            "    if (rst) y <= 0;\n"
            "    else y <= a + b;\n"
            "  end\n"
            "endmodule\n"
        )
        cand = generate_rtlil_candidate(src, src, "p_add", "xsafe-simple-gates", self.work / "gen_p")
        self.assertIn("__eda_opt", cand)
        self.assertIn("__eda_gold", cand)
        self.assertEqual(interface(src, "p_add").signature(), interface(cand, "p_add").signature())

        self.gold.write_text(src, encoding="utf-8")
        self.opt.write_text(cand, encoding="utf-8")
        # Default parameters: formal proof passes AND Demo evaluator sees real non-zero area.
        ok, msg = FormalChecker(timeout=20).verify(self.gold, self.opt, "p_add", self.work / "formal_def")
        self.assertTrue(ok, msg)
        dm = DemoEvaluator().evaluate(self.opt, "p_add", self.work / "demo_p")
        self.assertGreater(dm.area, 0.0)

        # Non-default parameter override compiles cleanly and is formally equivalent to baseline.
        if shutil.which(os.environ.get("IVERILOG_BIN", "iverilog")):
            for extra in ([], ["-Pp_add.W=12"]):
                proc = subprocess.run(
                    ["iverilog", "-g2012", "-t", "null", "-s", "p_add", *extra, str(self.opt)],
                    capture_output=True, text=True,
                )
                self.assertEqual(0, proc.returncode, proc.stderr)
        # Formal proof at overridden width W=12 using Yosys chparam.
        from src.tools.yosys_runner import run_yosys
        sat_log = run_yosys(
            "read_verilog -sv gold.v\nchparam -set W 12 p_add\nhierarchy -check -top p_add\nflatten\nproc\nasync2sync\nopt\ndesign -stash g\n"
            "design -reset\nread_verilog -sv opt.v\nchparam -set W 12 p_add\nhierarchy -check -top p_add\nflatten\nproc\nasync2sync\nopt\ndesign -stash c\n"
            "design -reset\ndesign -copy-from g -as g p_add\ndesign -copy-from c -as c p_add\n"
            "miter -equiv -flatten -make_assert g c miter\n"
            "sat -seq 4 -verify -prove-asserts -set-at 1 in_rst 1 -show-inputs -show-outputs miter\n",
            self.work, name="param12_equiv", timeout=30,
        )
        self.assertIn("SUCCESS", sat_log)
