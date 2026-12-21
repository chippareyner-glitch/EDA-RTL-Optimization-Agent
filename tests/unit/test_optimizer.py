import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError

from src.config import LLMConfig
from src.optimizer.llm_client import DeepSeekClient, ModelUnavailable
from src.optimizer.local_rules import source_candidates
from src.optimizer.opt_engine import OptEngine
from src.optimizer.reflector import classify_failure, diagnostic, feedback
from src.utils.verilog_helper import describe_signature_diff, extract_verilog, interface, top_name
from src.workflow.state import ElitePool, course_optimization_score, improves


class InterfaceTests(unittest.TestCase):
    def test_all_public_interfaces(self):
        root = Path(__file__).resolve().parents[2] / "opti_demo_repo/opti_demo-main/case"
        for i, count in enumerate((3, 8, 3, 4, 6, 8, 7, 9), start=1):
            with self.subTest(case=i):
                source = (root / f"case{i}/rtl.v").read_text()
                self.assertEqual(count, len(interface(source, top_name(source)).ports))

    def test_non_ansi_and_header_changes(self):
        src = "module x(a,b,z);input signed [2:0] a,b;output z; endmodule"
        ansi = "module x(input signed [2:0] a,b,output wire z); endmodule"
        signature = interface(src, "x").signature()
        self.assertEqual(signature, interface(ansi, "x").signature())
        for altered in (ansi.replace("2:0", "0:2"), ansi.replace("signed", "unsigned"),
                        ansi.replace("a,b", "b,a"), ansi.replace("output", "input")):
            self.assertNotEqual(signature, interface(altered, "x").signature())

    def test_parameter_default_and_order(self):
        s = "module f #(parameter W = (4+4), K = 2)(input [W-1:0] a, output z); endmodule"
        self.assertNotEqual(interface(s, "f").signature(), interface(s.replace("4+4", "4+3"), "f").signature())

    def test_model_contract(self):
        source = "module x(input a,output z); assign z=a; endmodule"
        client = MagicMock()
        engine = OptEngine(client)
        client.generate.return_value = "module x(input b,output z);assign z=b; endmodule"
        with self.assertRaisesRegex(ValueError, "signature"):
            engine.optimize(source, [])
        with self.assertRaises(ValueError):
            extract_verilog("incomplete answer")


class OptimizerTests(unittest.TestCase):
    def test_score_uses_course_weights(self):
        self.assertAlmostEqual(course_optimization_score(80, 60, 40, 20), 64)

    def test_area_depth_constraint(self):
        baseline = {"area": 20, "depth": 6}
        self.assertFalse(improves({"area": 1, "depth": 7}, baseline, baseline))
        self.assertTrue(improves({"area": 19, "depth": 6}, baseline, baseline))
        self.assertFalse(improves(baseline, baseline, baseline))
        self.assertTrue(improves({"area": 21, "depth": 4}, baseline, baseline, 4))

    def test_generic_arithmetic_rule_on_unseen_names(self):
        src = "module top(input [2:0] a,b,c,d,input s,output [5:0] p); assign p = s ? a*b : c*d; endmodule"
        self.assertIn(("share-mux-arithmetic", src.replace("s ? a*b : c*d", "(s ? a : c) * (s ? b : d)")),
                      source_candidates(src, "top"))

    def test_feedback_size(self):
        d = diagnostic("abcd\n" * 1000 + "ERROR: unproven z")
        self.assertIn("unproven z", d)
        self.assertLessEqual(len(d), 650)

    @patch("src.optimizer.llm_client.request.urlopen")
    def test_counts_real_api_usage(self, urlopen):
        client = DeepSeekClient(LLMConfig(api_key="fixture"))
        usage = {"prompt_tokens": 35, "completion_tokens": 21}
        data = {"choices": [{"finish_reason": "stop", "message": {"content": "rtl"}}], "usage": usage}
        urlopen.return_value.__enter__.return_value.read.return_value = json.dumps(data).encode()
        self.assertEqual("rtl", client.generate("prompt"))
        self.assertEqual((1, 35, 21), (client.attempts, client.prompt_tokens, client.completion_tokens))

    @patch("src.optimizer.llm_client.request.urlopen")
    def test_preflight_budget(self, urlopen):
        client = DeepSeekClient(LLMConfig(api_key="fixture"), token_limit=128)
        with self.assertRaises(ModelUnavailable):
            client.generate("test")
        urlopen.assert_not_called()

    @patch("src.optimizer.llm_client.time.sleep")
    @patch("src.optimizer.llm_client.request.urlopen")
    def test_bounded_retry_on_rate_limit(self, urlopen, sleep):
        client = DeepSeekClient(LLMConfig(api_key="fixture"))
        urlopen.side_effect = HTTPError("https://example.invalid", 429, "", {}, None)
        with self.assertRaises(ModelUnavailable):
            client.generate("prompt")
        self.assertEqual(3, client.attempts)

    def test_workflow_recovers_from_bad_model_candidate(self):
        from src.workflow.runner import run_case
        from src.tools.synth_evaluator import Metrics
        from src import config

        source = "module f(input a,b,output z);assign z=a&b;endmodule"
        wrong = source.replace("a&b", "a|b")
        better = source.replace("a&b", "b&a")
        model = MagicMock()
        model.generate.side_effect = [wrong, better]
        model.config.model = "mock"
        model.prompt_tokens = model.completion_tokens = model.attempts = 0
        model.usage_unknown = False
        with tempfile.TemporaryDirectory(dir=config.OUTPUT_DIR) as tmp:
            root = Path(tmp)
            rtl = root / "f.v"
            rtl.write_text(source)
            with patch("src.workflow.runner.DeepSeekClient", return_value=model), \
                 patch("src.workflow.runner.FormalChecker.verify", side_effect=[(False, "Mismatch: z"), (True, "proved")]), \
                 patch("src.workflow.runner.SynthEvaluator.evaluate", side_effect=[Metrics(10., 2), Metrics(8., 2)]):
                result, d = run_case(rtl, root / "out", backend="deepseek", rounds=2)
            self.assertEqual([False, True], [x["accepted"] for x in result["rounds"]])
            self.assertEqual(better, (d / "optimized.v").read_text().strip())
            self.assertIn("Mismatch: z", model.generate.call_args_list[1].args[0])

    def test_course_weighted_tradeoff_and_elite_pool(self):
        baseline = {"area": 100.0, "depth": 20}
        # Depth drop (-25%) with identical area improves weighted cost (0.5*1.0 + 0.3*0.75 = 0.725 < 0.8)
        self.assertTrue(improves({"area": 100.0, "depth": 15}, baseline, baseline))
        # Never accept area worse than baseline when max_depth is None
        self.assertFalse(improves({"area": 101.0, "depth": 10}, baseline, baseline))
        pool = ElitePool(baseline, max_size=2, temperature=0.5, seed=7)
        pool.add("r1", "module m1; endmodule", {"area": 95.0, "depth": 20})
        pool.add("r2", "module m2; endmodule", {"area": 80.0, "depth": 16})
        pool.add("r3", "module m3; endmodule", {"area": 99.0, "depth": 20})
        self.assertEqual(2, len(pool.entries))
        self.assertEqual("r2", pool.entries[0]["label"])
        self.assertIn(pool.sample_seed()["label"], {"r1", "r2"})
        pool.record_lesson(1, "r2", True, True, {"area": 80.0, "depth": 16}, baseline)
        self.assertIn("WIN", pool.lessons[0])

    def test_signature_diff_patch_and_failure_directives(self):
        src = "module p(input [3:0] a, input s, output [3:0] y);\n  assign y = s ? ~a + 1'b1 : a;\nendmodule\n"
        bad_sig = "module p(input [2:0] a, input sel, output [3:0] y);\n  assign y = a;\nendmodule\n"
        diff = describe_signature_diff(interface(src, "p"), interface(bad_sig, "p"))
        self.assertIn("missing ports ['s']", diff)
        self.assertIn("port 'a': expected (input [3:0]), got (input [2:0])", diff)

        patch = "<<<<<<< SEARCH\n  assign y = s ? ~a + 1'b1 : a;\n=======\n  assign y = ({4{s}} ^ a) + s;\n>>>>>>> REPLACE"
        client = MagicMock()
        client.generate.return_value = patch
        out = OptEngine(client).optimize(src, [], failed_code=src, repair_error="Output mismatch")
        self.assertIn("({4{s}} ^ a) + s", out)

        tag, directive = classify_failure("Port 'y': mismatch at t=0 (gold=1, opt=x)")
        self.assertEqual("UNINTENDED_X", tag)
        self.assertIn("out-of-range", directive)
        tag4, dir4 = classify_failure("Port 'FULL': mismatch at t=5 (gold=x, opt=0)")
        self.assertEqual("FOUR_STATE_X", tag4)
        self.assertIn("Preserve explicit 4-state", dir4)
        fb = feedback([], lessons=["R1 REJECT"], repair_error="Sequential BMC mismatch")
        self.assertIn("[RESET_OR_CLOCK]", fb)
        fb_win = feedback([{"verified": True, "accepted": True, "message": "Area=36.708, depth=4; new best"}])
        self.assertNotIn("[REJECTED]", fb_win)
        self.assertIn("Last verified best", fb_win)
        fb_equiv = feedback([{"verified": True, "accepted": False, "message": "Area=38.57, depth=4; no gain"}])
        self.assertNotIn("[REJECTED]", fb_equiv)
        self.assertIn("equivalent, no PPA gain", fb_equiv)

    def test_inround_repair_and_failfast_sim_and_hybrid_feedback(self):
        from src.utils.verilog_helper import quick_syntax_check
        from src.workflow.runner import run_case
        from src.tools.synth_evaluator import Metrics
        from src import config

        source = "module f(input a,b,output z);\n  assign z = a & b;\nendmodule\n"
        bad_construct = "module f(input a,b,output z);\n  initial $display(a);\n  assign z = b & a;\nendmodule\n"
        bad_syntax = "module f(input a,b,output z);\n  assign z = a & ;\nendmodule\n"
        patch_fix = "<<<<<<< SEARCH\n  assign z = a & b;\n=======\n  assign z = b & a;\n>>>>>>> REPLACE"
        model = MagicMock()
        # Attempt 1 fails syntax construct check -> Attempt 2 fails 50ms compile check -> Attempt 3 repairs in-round via patch!
        model.generate.side_effect = [bad_construct, bad_syntax, patch_fix]
        model.config.model = "mock"
        model.prompt_tokens = model.completion_tokens = model.attempts = 0
        model.usage_unknown = False
        with tempfile.TemporaryDirectory(dir=config.OUTPUT_DIR) as tmp:
            root = Path(tmp)
            rtl = root / "f.v"
            tb = root / "tb.v"
            rtl.write_text(source, encoding="utf-8")
            tb.write_text("module tb; endmodule", encoding="utf-8")
            syn = quick_syntax_check(bad_syntax, "f", root)
            if syn:
                self.assertIn("Line 2:", syn)
            with patch("src.workflow.runner.DeepSeekClient", return_value=model), \
                 patch("src.workflow.runner.EquivalenceChecker.verify", side_effect=[
                     (False, "[FAIL] Port 'z': mismatch at t=2 [inputs@2: a=1, b=0]"),
                     (True, "[PASS]"),
                 ]) as sim_mock, \
                 patch("src.workflow.runner.FormalChecker.verify") as formal_mock, \
                 patch("src.workflow.runner.SynthEvaluator.evaluate", return_value=Metrics(10., 2)):
                result, _ = run_case(rtl, root / "out", tb=tb, backend="deepseek", rounds=1)
            self.assertEqual(3 if syn else 2, model.generate.call_count)
            self.assertIn("[SYNTAX_ERROR]", model.generate.call_args_list[1].args[0])
            self.assertGreaterEqual(sim_mock.call_count, 1)
            # Fail-fast pyramid: formal SAT skipped after fast simulation mismatch!
            formal_mock.assert_not_called()
            self.assertIn("mismatch at t=2", result["rounds"][0]["message"])

        # Hybrid backend passes repair context across its two LLM rounds
        hybrid_model = MagicMock()
        wrong = source.replace("a & b", "a | b")
        better = source.replace("a & b", "b & a")
        hybrid_model.generate.side_effect = [wrong, better]
        hybrid_model.config.model = "mock"
        hybrid_model.prompt_tokens = hybrid_model.completion_tokens = hybrid_model.attempts = 0
        hybrid_model.usage_unknown = False
        with tempfile.TemporaryDirectory(dir=config.OUTPUT_DIR) as tmp:
            root = Path(tmp)
            rtl = root / "f.v"
            rtl.write_text(source, encoding="utf-8")
            with patch("src.workflow.runner.DeepSeekClient", return_value=hybrid_model), \
                 patch("src.workflow.runner.generate_rtlil_candidate", side_effect=ValueError("skip")), \
                 patch("src.workflow.runner.FormalChecker.verify", side_effect=[(False, "Output mismatch (witness a=2'b10 | outputs: z: gold=0 vs opt=1)"), (True, "proved")]), \
                 patch("src.workflow.runner.SynthEvaluator.evaluate", side_effect=[Metrics(10., 2), Metrics(8., 2)]):
                res, _ = run_case(rtl, root / "hout", backend="hybrid", rounds=2)
            self.assertEqual([False, True], [r["verified"] for r in res["rounds"]])
            self.assertIn("Previous rejected candidate", hybrid_model.generate.call_args_list[1].args[0])
            self.assertIn("witness a=2'b10", hybrid_model.generate.call_args_list[1].args[0])

    def test_hybrid_keeps_local_budget_and_records_model_unavailability(self):
        from src.config import OUTPUT_DIR
        from src.tools.synth_evaluator import Metrics
        from src.workflow.runner import run_case

        source = "module f(input a,b,output z); assign z = a & b; endmodule\n"
        local_candidate = source.replace("a & b", "b & a")
        model = MagicMock()
        model.active_model = "mock"
        model.prompt_tokens = model.completion_tokens = model.attempts = 0
        model.usage_unknown = False
        model.generate.side_effect = ModelUnavailable("DeepSeek HTTP 503")

        with tempfile.TemporaryDirectory(dir=OUTPUT_DIR) as tmp:
            root = Path(tmp)
            rtl = root / "f.v"
            rtl.write_text(source, encoding="utf-8")
            rules = [("fixture-rewrite", lambda text, top: local_candidate)]
            with patch("src.workflow.runner.DeepSeekClient", return_value=model), \
                 patch("src.workflow.runner.SOURCE_RULES", rules), \
                 patch("src.workflow.runner.FormalChecker.verify", return_value=(True, "proved")), \
                 patch("src.workflow.runner.SynthEvaluator.evaluate", side_effect=[
                     Metrics(10., 2), Metrics(8., 2), Metrics(10., 2), Metrics(8., 2),
                 ]):
                local, _ = run_case(rtl, root / "local", rounds=1)
                mixed, _ = run_case(rtl, root / "hybrid", backend="hybrid", rounds=1, model_rounds=1)

            self.assertEqual(local["final_sha256"], mixed["final_sha256"])
            self.assertEqual((1, 1), (mixed["local_rounds"], mixed["model_rounds"]))
            self.assertEqual(local["rounds"][0], mixed["rounds"][0])
            failed = mixed["rounds"][1]
            self.assertEqual("llm-area_and_delay", failed["source"])
            self.assertIn("503", mixed["model_status"])
            self.assertNotIn("metrics", failed)
            model.generate.assert_called_once()

    def test_experience_tiers_promotion_demotion_and_anti_patterns(self):
        from src.config import OUTPUT_DIR
        from src.optimizer.experience import ExperienceStore, Skill, structural_features

        rtl_a = "module a(input [3:0] x, y, input s, output [3:0] z); assign z = s ? (x + y) : (x - y); endmodule\n"
        rtl_b = "module b(input [7:0] p, q, input m, output [7:0] r); assign r = m ? (p + q) : (p - q); endmodule\n"
        rtl_c = "module c(input [5:0] u, v, input k, output [5:0] w); assign w = k ? (u + v) : (u - v); endmodule\n"
        self.assertIn("mux_arith", structural_features(rtl_a))

        with tempfile.TemporaryDirectory(dir=OUTPUT_DIR) as tmp:
            store = ExperienceStore(Path(tmp) / "skills.sqlite3")
            skill = Skill(("mux", "add", "subtract"), "Share one add/sub via conditional invert", "Same operand width")
            sid1 = store.record(skill, "d1", rtl_a, rtl_a + " ", {"area": 100, "depth": 10}, {"area": 80, "depth": 9}, "ev1", design_family="fam1")
            self.assertEqual({"skill:low": 1}, store.summary())
            sid2 = store.record(skill, "d2", rtl_b, rtl_b + " ", {"area": 100, "depth": 10}, {"area": 85, "depth": 9}, "ev2", design_family="fam2")
            self.assertEqual(sid1, sid2)
            self.assertEqual({"skill:medium": 1}, store.summary())
            store.record_outcome([sid1], succeeded=True, improved=True)
            self.assertEqual({"skill:high": 1}, store.summary())
            store.record_anti_pattern(
                ("mux", "add", "subtract"),
                "Avoid reading bit [N] of an [N-1:0] wire",
                "Check MSB index",
                "d1", "UNINTENDED_X", "ev_bad", sequential=False, design_family="fam1",
            )
            bundle = store.retrieve_bundle("d3", rtl_c, design_family="fam3")
            self.assertIn(sid1, bundle["skills"])
            self.assertEqual("high", bundle["skills"][sid1]["confidence"])
            self.assertEqual(1, len(bundle["do_not_use"]))
            # Repeated failures on the SAME design family must NOT demote a positive skill
            store.record_outcome([sid1], succeeded=False, design_key="same_fam")
            store.record_outcome([sid1], succeeded=False, design_key="same_fam")
            self.assertEqual("high", store.summary().get("skill:high") and "high")
            # Failures across two DISTINCT design families DO demote it to do_not_use
            store.record_outcome([sid1], succeeded=False, design_key="other_fam_1")
            store.record_outcome([sid1], succeeded=False, design_key="other_fam_2")
            self.assertEqual("do_not_use", store.summary().get("skill:do_not_use") and "do_not_use")
            bundle_after = store.retrieve_bundle("d3", rtl_c, design_family="fam3")
            self.assertEqual({}, bundle_after["skills"])

    def test_rule_dsl_validation_and_rewriting(self):
        from src.optimizer.rule_dsl import RuleSpec, apply_rule_to_verilog, validate_rule_spec

        good = RuleSpec(
            name="mul_distrib_factor",
            lhs={"op": "add", "args": [
                {"op": "mul", "args": [{"var": "A"}, {"var": "B"}]},
                {"op": "mul", "args": [{"var": "A"}, {"var": "C"}]},
            ]},
            rhs={"op": "mul", "args": [
                {"var": "A"},
                {"op": "add", "args": [{"var": "B"}, {"var": "C"}]},
            ]},
        )
        vars_s, ops_s = validate_rule_spec(good)
        self.assertEqual(["A", "B", "C"], vars_s)
        self.assertIn("mul", ops_s)

        bad = RuleSpec(name="unbound", lhs={"var": "A"}, rhs={"op": "add", "args": [{"var": "A"}, {"var": "Z"}]})
        with self.assertRaisesRegex(ValueError, "unbound"):
            validate_rule_spec(bad)

        src = "module m(input [7:0] x, y, z, output [7:0] out);\n  assign out = x * y + x * z;\nendmodule\n"
        rewritten, changed = apply_rule_to_verilog(src, good)
        self.assertTrue(changed)
        self.assertIn("(x * (y + z))", rewritten)

        # Do not rewrite designs containing explicit 4-state x literals
        x_src = "module mx(input [7:0] x, y, z, output [7:0] out);\n  assign out = 1'b0 ? 8'hxx : x * y + x * z;\nendmodule\n"
        _, x_changed = apply_rule_to_verilog(x_src, good)
        self.assertFalse(x_changed)

    def test_rule_verifier_proves_sound_and_rejects_trap(self):
        from src.optimizer.rule_dsl import RuleSpec
        from src.optimizer.rule_verifier import verify_rule_formal

        sound = RuleSpec(
            name="add_sub_cancel",
            lhs={"op": "sub", "args": [{"op": "add", "args": [{"var": "A"}, {"var": "B"}]}, {"var": "B"}]},
            rhs={"var": "A"},
        )
        st_ok, _, mat_ok = verify_rule_formal(sound, widths=(4, 8))
        self.assertEqual("verified", st_ok)
        self.assertTrue(all(x["status"] == "proved" for x in mat_ok))

        trap = RuleSpec(
            name="bad_shift_trap",
            lhs={"op": "shl", "args": [{"op": "shr", "args": [{"var": "A"}, {"const": 1}]}, {"const": 1}]},
            rhs={"var": "A"},
            signed_modes=(False,),
        )
        st_bad, reason_bad, _ = verify_rule_formal(trap, widths=(4,))
        self.assertEqual("rejected", st_bad)
        self.assertIn("Counterexample", reason_bad)

    def test_formal_timeout_circuit_breaker(self):
        from src.config import OUTPUT_DIR
        from src.tools.synth_evaluator import Metrics
        from src.workflow.runner import run_case

        source = "module f(input a, b, output z); assign z = a & b; endmodule\n"
        cands = [
            f"module f(input a, b, output z); wire t{i} = a & b; assign z = t{i}; endmodule\n"
            for i in range(4)
        ]
        model = MagicMock()
        model.generate.side_effect = cands
        model.active_model = "mock"
        model.prompt_tokens = model.completion_tokens = model.attempts = 0
        model.usage_unknown = False
        with tempfile.TemporaryDirectory(dir=OUTPUT_DIR) as tmp:
            root = Path(tmp)
            rtl = root / "f.v"
            rtl.write_text(source, encoding="utf-8")
            with patch("src.workflow.runner.DeepSeekClient", return_value=model), \
                 patch("src.workflow.runner.FormalChecker.verify", return_value=(False, "Yosys formal failed (timed out after 60s)")) as fm, \
                 patch("src.workflow.runner.SynthEvaluator.evaluate", return_value=Metrics(10., 2)):
                res, _ = run_case(rtl, root / "out", backend="deepseek", rounds=4)
            # Stops calling formal after 2 timeouts while keeping baseline_fallback (never accepts unproven RTL)
            self.assertEqual(2, fm.call_count)
            self.assertEqual("baseline_fallback", res["selection"])
            self.assertIn("repeated timeouts", res["rounds"][2]["message"])
            self.assertIn("repeated timeouts", res["rounds"][3]["message"])

    def test_repeated_rtl_stops_wasting_retries(self):
        from src.config import OUTPUT_DIR
        from src.tools.synth_evaluator import Metrics
        from src.workflow.runner import run_case

        source = "module f(input a, b, output z); assign z = a & b; endmodule\n"
        model = MagicMock()
        model.active_model = "mock"
        model.prompt_tokens = model.completion_tokens = model.attempts = 0
        model.usage_unknown = False
        model.generate.return_value = source
        with tempfile.TemporaryDirectory(dir=OUTPUT_DIR) as tmp:
            root = Path(tmp)
            rtl = root / "f.v"
            rtl.write_text(source, encoding="utf-8")
            with patch("src.workflow.runner.DeepSeekClient", return_value=model), \
                 patch("src.workflow.runner.SynthEvaluator.evaluate", return_value=Metrics(10., 2)):
                res, _ = run_case(rtl, root / "out", backend="deepseek", rounds=3)
            # R1: 2 dup attempts -> streak=1; R2: 1 dup attempt -> streak=2; R3: 1 dup attempt -> streak=3 (4 total, not 9!)
            self.assertEqual(4, model.generate.call_count)
            self.assertTrue(all("Repeated RTL" in r["message"] for r in res["rounds"]))

    def test_post_model_polish_promotes_lower_area_feasible_seed(self):
        from src.config import OUTPUT_DIR
        from src.tools.synth_evaluator import Metrics
        from src.workflow.runner import run_case

        source = "module f(input a, b, output z); assign z = a & b; endmodule\n"
        cand = "module f(input a, b, output z); assign z = b & a; endmodule\n"
        polished = "module f(input a, b, output z); assign z = ~(~a | ~b); endmodule\n"
        with tempfile.TemporaryDirectory(dir=OUTPUT_DIR) as tmp:
            root = Path(tmp)
            rtl = root / "f.v"
            sup = root / "sup.v"
            rtl.write_text(source, encoding="utf-8")
            sup.write_text(cand, encoding="utf-8")
            with patch("src.workflow.runner.RTLIL_SYNTH_RULES", ["xsafe-level-aig"]), \
                 patch("src.workflow.runner.generate_rtlil_candidate", return_value=polished), \
                 patch("src.workflow.runner.FormalChecker.verify", return_value=(True, "proved")), \
                 patch("src.workflow.runner.SynthEvaluator.evaluate", side_effect=[
                     Metrics(100., 10),  # baseline
                     Metrics(90., 10),   # supplied candidate (accepted)
                     Metrics(86., 9),    # post-polish wins!
                 ]):
                res, _ = run_case(rtl, root / "out", backend="local", rounds=1,
                                  candidates=[sup], polish_after_model=True)
            self.assertEqual({"area": 86., "depth": 9}, res["final"])
            self.assertEqual(1, len(res["post_polish"]))
            self.assertTrue(res["post_polish"][0]["accepted"])

    def test_structure_analyzer_detects_key_opportunities(self):
        from src.config import OUTPUT_DIR
        from src.optimizer.structure_analyzer import analyze_rtl_file

        cmp_sub_rtl = """module cs(input [7:0] a, b, c, output [7:0] y);
  wire [7:0] s1 = (a >= b) ? (a - b) : a;
  assign y = (s1 > c) ? (s1 - c) : s1;
endmodule
"""
        mul_rtl = """module mm(input sel, input [3:0] a, b, c, d, output [7:0] y);
  assign y = sel ? (a * b) : (c * d);
endmodule
"""
        with tempfile.TemporaryDirectory(dir=OUTPUT_DIR) as tmp:
            root = Path(tmp)
            cs_path = root / "cs.v"
            mm_path = root / "mm.v"
            cs_path.write_text(cmp_sub_rtl, encoding="utf-8")
            mm_path.write_text(mul_rtl, encoding="utf-8")
            cs_rep = analyze_rtl_file(cs_path)
            mm_rep = analyze_rtl_file(mm_path)

        cs_opps = {o["kind"]: o for o in cs_rep["opportunities"]}
        self.assertIn("cmp_sub_chain", cs_opps)
        chain = cs_opps["cmp_sub_chain"]
        self.assertEqual(2, chain["stages"])
        self.assertEqual(1, chain["needs_neq_count"])
        self.assertEqual("ge", chain["stage_summary"][0]["mode"])
        self.assertEqual("gt", chain["stage_summary"][1]["mode"])
        self.assertLess(chain["stage_summary"][0]["depth"], chain["stage_summary"][1]["depth"])

        mm_opps = {o["kind"]: o for o in mm_rep["opportunities"]}
        self.assertIn("mux_mul_bank", mm_opps)
        self.assertEqual(2, mm_opps["mux_mul_bank"]["mul_count"])

    def test_strategy_executor_omits_neq_and_proves_equivalence(self):
        from src.config import OUTPUT_DIR
        from src.optimizer.rtlil_arith import _KEEP_UNDEFINED, _elaborate
        from src.optimizer.strategy_executor import (
            _has_explicit_xz,
            apply_cmp_sub_plan,
            execute_cmp_sub_plan,
        )
        from src.tools.formal_checker import FormalChecker

        rtl_src = """module cs2(input [5:0] a, b, c, output [5:0] y);
  wire [5:0] s1 = (a >= b) ? (a - b) : a;
  assign y = (s1 > c) ? (s1 - c) : s1;
endmodule
"""
        loop_src = """module csl(input [5:0] a, b, output reg [5:0] y);
  integer i;
  reg [5:0] r;
  reg [5:0] t;
  always @(*) begin
    r = a;
    for (i = 0; i < 3; i = i + 1) begin
      if (b != 0) begin
        t = b + i[5:0];
        if (r >= t) r = r - t;
      end
    end
    y = r;
  end
endmodule
"""
        self.assertTrue(_has_explicit_xz("assign y = sel ? 8'hxx : a;"))
        self.assertTrue(_has_explicit_xz("casez (s) 2'b1?: y = 1; endcase"))
        self.assertFalse(_has_explicit_xz(rtl_src))

        with tempfile.TemporaryDirectory(dir=OUTPUT_DIR) as tmp:
            root = Path(tmp)
            gold = root / "cs2.v"
            gold.write_text(rtl_src, encoding="utf-8")
            (root / "input.v").write_text(rtl_src, encoding="utf-8")
            doc = _elaborate(rtl_src, "cs2", _KEEP_UNDEFINED, root, {})
            changed, stats = apply_cmp_sub_plan(doc, "cs2", {"default_arch": "native"}, min_stages=2)
            self.assertTrue(changed)
            self.assertEqual({"stages": 2, "native": 2, "sklansky": 0, "kept": 0, "neq_saved": 1}, stats)

            code, exec_stats, _ = execute_cmp_sub_plan(
                rtl_src, rtl_src, "cs2", {"default_arch": "alt_odd"}, root / "exec", min_stages=2
            )
            self.assertEqual({"stages": 2, "native": 1, "sklansky": 1, "kept": 0, "neq_saved": 0}, exec_stats)
            cand = root / "cand.v"
            cand.write_text(code, encoding="utf-8")
            ok, msg = FormalChecker().verify(gold, cand, "cs2", root / "formal")
            self.assertTrue(ok, msg)

            loop_gold = root / "csl.v"
            loop_gold.write_text(loop_src, encoding="utf-8")
            loop_code, loop_stats, _ = execute_cmp_sub_plan(
                loop_src, loop_src, "csl", {"default_arch": "sklansky"}, root / "loop", min_stages=2
            )
            self.assertGreaterEqual(loop_stats["stages"], 2)
            self.assertEqual(loop_stats["stages"], loop_stats["sklansky"])
            loop_cand = root / "loop_cand.v"
            loop_cand.write_text(loop_code, encoding="utf-8")
            lok, lmsg = FormalChecker().verify(loop_gold, loop_cand, "csl", root / "loop_formal")
            self.assertTrue(lok, lmsg)

    def test_strategy_planner_parses_and_executes_with_mock_llm(self):
        from src.config import OUTPUT_DIR
        from src.optimizer.strategy_planner import (
            parse_strategy_plan,
            plan_and_optimize_cmp_sub,
        )

        raw = """```json
{"name":"mix_ge_gt","rationale":"Use native on no-neq ge stage","per_stage":["native","sklansky"],"default_arch":"native","post_recipe":"none"}
```"""
        plan, post, rationale = parse_strategy_plan(raw, 2)
        self.assertEqual(["native", "sklansky"], plan["per_stage"])
        self.assertEqual("none", post)
        self.assertIn("native", rationale)

        with self.assertRaisesRegex(ValueError, "post_recipe"):
            parse_strategy_plan('{"default_arch":"native","post_recipe":"bad_recipe"}', 2)

        rtl_src = """module cs_p(input [5:0] a, b, c, output [5:0] y);
  wire [5:0] s1 = (a >= b) ? (a - b) : a;
  assign y = (s1 > c) ? (s1 - c) : s1;
endmodule
"""
        mock_client = MagicMock()
        mock_client.active_model = "mock"
        mock_client.attempts = 2
        mock_client.prompt_tokens = 100
        mock_client.completion_tokens = 40
        mock_client.generate.side_effect = [
            raw,
            raw,  # duplicate must be detected & skipped cleanly
        ]
        with tempfile.TemporaryDirectory(dir=OUTPUT_DIR) as tmp:
            root = Path(tmp)
            rtl = root / "cs_p.v"
            rtl.write_text(rtl_src, encoding="utf-8")
            res = plan_and_optimize_cmp_sub(
                rtl, root / "out", max_rounds=2, client=mock_client
            )
        self.assertEqual(2, len(res["rounds"]))
        self.assertEqual("duplicate_plan", res["rounds"][1]["status"])
        self.assertIn("metrics", res["rounds"][0])
        self.assertEqual(1, res["rounds"][0]["stats"]["neq_saved"])

    def test_deferred_cmp_sub_polish_recovers_area_via_deepsyn(self):
        from src.config import OUTPUT_DIR
        from src.tools.synth_evaluator import Metrics
        from src.workflow.runner import run_case

        source = "module f(input a, b, output z); assign z = a & b; endmodule\n"
        cmp_cand = "module f(input a, b, output z); wire t = a & b; assign z = t; endmodule\n"
        polished = "module f(input a, b, output z); assign z = ~(~a | ~b); endmodule\n"
        with tempfile.TemporaryDirectory(dir=OUTPUT_DIR) as tmp:
            root = Path(tmp)
            rtl = root / "f.v"
            rtl.write_text(source, encoding="utf-8")
            with patch("src.workflow.runner.SOURCE_RULES", []), \
                 patch("src.workflow.runner.RTLIL_ARITH_RULES", ["cmp-sub-alt-odd"]), \
                 patch("src.workflow.runner.RTLIL_SYNTH_RULES", []), \
                 patch("src.workflow.runner.generate_rtlil_candidate", side_effect=[cmp_cand, polished, polished]), \
                 patch("src.workflow.runner.FormalChecker.verify", return_value=(True, "proved")), \
                 patch("src.workflow.runner.SynthEvaluator.evaluate", side_effect=[
                     Metrics(100., 10),  # baseline
                     Metrics(108., 8),   # cmp-sub-alt-odd: raw area > base, depth < base -> deferred!
                     Metrics(88., 9),    # deferred-polish:xsafe-deepsyn wins!
                 ]):
                res, _ = run_case(rtl, root / "out", backend="local", rounds=5)
            self.assertEqual({"area": 88., "depth": 9}, res["final"])
            self.assertEqual("verified_candidate", res["selection"])
            self.assertTrue(any(r["accepted"] and r["source"] == "deferred-polish:xsafe-deepsyn"
                                for r in res["deferred_polish"]))





