"""Unit tests for G2 generalization upgrades: strict/cross-flow selection, playbook routing,
wide mux-add sharing, MCM odd-kernel sharing, FSM state minimization, and input-reg retiming.
"""

from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from src.optimizer.beam_search import run_pareto_beam
from src.optimizer.fsm_min import minimize_fsm_states
from src.optimizer.local_rules import retime_input_regs
from src.optimizer.playbook import match_playbook_hints
from src.optimizer.rtlil_arith import generate_rtlil_candidate
from src.tools.formal_checker import FormalChecker
from src.utils.verilog_helper import interface
from src.workflow.state import is_strict_feasible


class G2GeneralizationTests(unittest.TestCase):
    def test_is_strict_feasible_distinguishes_tied_area(self):
        base = {"area": 100.0, "delay_ps": 500.0, "depth": 10}
        self.assertFalse(is_strict_feasible({"area": 100.0, "delay_ps": 200.0, "depth": 5}, base))
        self.assertTrue(is_strict_feasible({"area": 99.0, "delay_ps": 500.0, "depth": 10}, base))
        self.assertFalse(is_strict_feasible({"area": 90.0, "delay_ps": 501.0, "depth": 9}, base))

    def test_beam_strict_prefers_area_reducing_and_cross_flow_recheck(self):
        src = "module m(input a, output y); assign y = a; endmodule\n"
        spec = interface(src, "m")
        base = {"area": 100.0, "delay_ps": 500.0, "depth": 10}
        seeds = [{"label": "base", "elab": src, "metrics": base, "s_digest": b"b"}]

        # Fake 3 candidates:
        #   op_tied: area=100, delay=200 (best weighted, NOT strict!)
        #   op_s1:   area=98,  delay=400 (strict on flow1, FAILS flow2!)
        #   op_s2:   area=97,  delay=450 (strict on BOTH flow1 and flow2!)
        metrics_map = {
            "op_tied": {"area": 100.0, "delay_ps": 200.0, "depth": 5},
            "op_s1": {"area": 98.0, "delay_ps": 400.0, "depth": 8},
            "op_s2": {"area": 97.0, "delay_ps": 450.0, "depth": 9},
        }
        sec_map = {
            None: {"area": 100.0, "delay_ps": 500.0, "depth": 10},
            "op_s1": {"area": 105.0, "delay_ps": 420.0, "depth": 8},
            "op_s2": {"area": 95.0, "delay_ps": 460.0, "depth": 9},
        }

        def fake_gen(_elab, _orig, _top, op_name, _work):
            return f"module m(input a, output y); wire w_{op_name} = a; assign y = w_{op_name}; endmodule\n"

        def fake_measure(cand_path, _dir):
            txt = Path(cand_path).read_text(encoding="utf-8")
            for k, v in metrics_map.items():
                if f"w_{k} " in txt:
                    return dict(v), {}
            return {"area": 200.0, "delay_ps": 900.0, "depth": 20}, {}

        def fake_sec_eval(cand_path, _dir):
            if cand_path is None:
                return dict(sec_map[None])
            txt = Path(cand_path).read_text(encoding="utf-8")
            for k in ("op_s1", "op_s2"):
                if f"w_{k} " in txt:
                    return dict(sec_map[k])
            return {"area": 100.0, "delay_ps": 500.0, "depth": 10}

        fake_budget = {
            "tier": "small", "beam_width": 2, "max_l1_seeds": 2,
            "l1_ops": ("op_tied", "op_s1", "op_s2"), "l2_ops": (), "mt_ops": (), "op_timeout": 5.0,
        }
        with tempfile.TemporaryDirectory() as td, \
             patch("src.optimizer.beam_search.choose_beam_budget", return_value=fake_budget), \
             patch("src.optimizer.beam_search.generate_rtlil_candidate", side_effect=fake_gen):
            w_strict, _ = run_pareto_beam(
                seeds, src, "m", spec, base, base, Path(td) / "r1",
                measure_fn=fake_measure, sec_fn=lambda _p: (True, "ok"),
                workers=1, use_mockturtle=False, selection_mode="strict",
            )
            self.assertIsNotNone(w_strict)
            self.assertTrue(w_strict["chain"].endswith("op_s1"))

            w_dual, _ = run_pareto_beam(
                seeds, src, "m", spec, base, base, Path(td) / "r2",
                measure_fn=fake_measure, sec_fn=lambda _p: (True, "ok"),
                workers=1, use_mockturtle=False, selection_mode="strict",
                secondary_eval_fn=fake_sec_eval,
            )
            self.assertIsNotNone(w_dual)
            self.assertTrue(w_dual["chain"].endswith("op_s2"))

            w_weighted, _ = run_pareto_beam(
                seeds, src, "m", spec, base, base, Path(td) / "r3",
                measure_fn=fake_measure, sec_fn=lambda _p: (True, "ok"),
                workers=1, use_mockturtle=False, selection_mode="weighted",
            )
            self.assertIsNotNone(w_weighted)
            self.assertTrue(w_weighted["chain"].endswith("op_tied"))

    def test_playbook_routes_fsm_memory_mux_add_mcm_and_retime(self):
        fsm_src = (
            "module f(input clk, rst, x, output reg z); "
            "localparam A=2'd0, B=2'd1; reg [1:0] state, next_state; "
            "always @(posedge clk) if (rst) state <= A; else state <= next_state; "
            "always @(*) case (state) A: next_state = B; default: next_state = A; endcase endmodule"
        )
        ids = [h["id"] for h in match_playbook_hints({"sequential": True, "has_tainted_xz": False, "top_cell_types": {"$dff": 2}, "opportunities": []}, fsm_src)]
        self.assertIn("fsm_state_opt", ids)
        self.assertNotIn("generic_eqsat_mul", ids)
        self.assertNotIn("multi_input_accum", ids)

        mem_src = (
            "module mf(input clk, input [7:0] d, output reg [7:0] q); "
            "reg [7:0] m1[7:0]; reg [7:0] m2[7:0]; always @(posedge clk) q <= d; endmodule"
        )
        mids = [h["id"] for h in match_playbook_hints({"sequential": True, "has_tainted_xz": False, "top_cell_types": {"$add": 1}, "opportunities": []}, mem_src)]
        self.assertIn("memory_folding", mids)
        self.assertNotIn("shallow_stack_occupancy", mids)

        mux_add_src = "module ma(input s, input [15:0] a,b,c,d, output [16:0] y); assign y = s ? a+b : c+d; endmodule"
        self.assertIn("mux_arith_sharing", [h["id"] for h in match_playbook_hints({"sequential": False, "has_tainted_xz": False, "top_cell_types": {"$add": 2, "$mux": 1}, "opportunities": []}, mux_add_src)])

        mcm_src = "module mc(input [15:0] x, output [15:0] y, z); assign y = 7 * x; assign z = 21 * x; endmodule"
        self.assertIn("mcm_sharing", [h["id"] for h in match_playbook_hints({"sequential": False, "has_tainted_xz": False, "top_cell_types": {"$mul": 2}, "opportunities": []}, mcm_src)])

        ret_src = "module rt(input clk, a, b, c, output reg s); reg ra, rb, rc; always @(posedge clk) begin ra <= a; rb <= b; rc <= c; s <= ra + rb + rc; end endmodule"
        self.assertIn("register_retiming", [h["id"] for h in match_playbook_hints({"sequential": True, "has_tainted_xz": False, "top_cell_types": {"$add": 2, "$dff": 4}, "opportunities": []}, ret_src)])

    @unittest.skipUnless(shutil.which("yosys"), "requires Yosys")
    def test_wide_mux_add_sharing_and_mcm_share_formal_equiv(self):
        fc = FormalChecker()
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            # 1. Mutually exclusive 16-bit adders inside always @(*) if/else
            src_add = (
                "module m_add(input s, input [15:0] a, b, c, d, output reg [16:0] z);\n"
                "always @(*) begin if (s) z = a + b; else z = c + d; end\nendmodule\n"
            )
            opt_add = generate_rtlil_candidate(src_add, src_add, "m_add", "mux-mul-share", td / "g_add")
            g1, o1 = td / "g1.v", td / "o1.v"
            g1.write_text(src_add, encoding="utf-8")
            o1.write_text(opt_add, encoding="utf-8")
            ok, msg = fc.verify(str(g1), str(o1), "m_add", str(td / "f1"))
            self.assertTrue(ok, msg)

            # 2. General MCM odd-kernel sharing (9, 23, 81 -> 3 adders)
            src_mcm = (
                "module m_mcm(input [15:0] x, output [15:0] y, z, w);\n"
                "assign y = 9 * x; assign z = 23 * x; assign w = 81 * x;\nendmodule\n"
            )
            opt_mcm = generate_rtlil_candidate(src_mcm, src_mcm, "m_mcm", "mcm-share", td / "g_mcm")
            self.assertEqual(opt_mcm.count(" + ") + opt_mcm.count(" - "), 3)
            g2, o2 = td / "g2.v", td / "o2.v"
            g2.write_text(src_mcm, encoding="utf-8")
            o2.write_text(opt_mcm, encoding="utf-8")
            ok, msg = fc.verify(str(g2), str(o2), "m_mcm", str(td / "f2"))
            self.assertTrue(ok, msg)

    @unittest.skipUnless(shutil.which("yosys"), "requires Yosys")
    def test_fsm_min_and_retime_input_regs_formal_equiv(self):
        fc = FormalChecker()
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            # 1. Deterministic 4-state FSM where S0==S2 and S1==S3
            src_fsm = """
module m_fsm(input clk, input rst, input x, output reg y);
    localparam S0 = 2'b00, S1 = 2'b01, S2 = 2'b10, S3 = 2'b11;
    reg [1:0] state, next_state;
    always @(posedge clk or posedge rst) begin
        if (rst) state <= S0;
        else state <= next_state;
    end
    always @(*) begin
        case (state)
            S0: if (x == 1) begin next_state = S1; y = 1; end else begin next_state = S2; y = 0; end
            S1: if (x == 1) begin next_state = S3; y = 0; end else begin next_state = S0; y = 1; end
            S2: if (x == 1) begin next_state = S3; y = 1; end else begin next_state = S0; y = 0; end
            S3: if (x == 1) begin next_state = S1; y = 0; end else begin next_state = S2; y = 1; end
            default: begin next_state = S0; y = 0; end
        endcase
    end
endmodule
"""
            opt_fsm = minimize_fsm_states(src_fsm, "m_fsm")
            self.assertNotEqual(opt_fsm, src_fsm)
            self.assertIn("reg next_state, state;", opt_fsm)
            gf, of = td / "gf.v", td / "of.v"
            gf.write_text(src_fsm, encoding="utf-8")
            of.write_text(opt_fsm, encoding="utf-8")
            ok, msg = fc.verify(str(gf), str(of), "m_fsm", str(td / "ff"))
            self.assertTrue(ok, msg)

            # 2. Input-register reduction retiming
            src_ret = """
module m_ret(input clk, a, b, c, output reg s);
    reg ra, rb, rc;
    always @(posedge clk) begin
        ra <= a;
        rb <= b;
        rc <= c;
        s <= ra + rb + rc;
    end
endmodule
"""
            opt_ret = retime_input_regs(src_ret, "m_ret")
            self.assertIn("opt_ret_s <= a + b + c;", opt_ret)
            self.assertIn("s <= opt_ret_s;", opt_ret)
            gr, or_ = td / "gr.v", td / "or.v"
            gr.write_text(src_ret, encoding="utf-8")
            or_.write_text(opt_ret, encoding="utf-8")
            ok, msg = fc.verify(str(gr), str(or_), "m_ret", str(td / "fr"))
            self.assertTrue(ok, msg)
