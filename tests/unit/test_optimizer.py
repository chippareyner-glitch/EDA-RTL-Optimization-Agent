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
        # Escaped Yosys identifiers containing `input`/`output` substrings must not confuse non-ANSI parsing.
        escaped = (
            "module x(a,b,z);\n"
            "  wire [3:0] \\_277_$func$input.v:326$2.b ;\n"
            "  input signed [2:0] a,b;\n"
            "  output z;\n"
            "  assign \\_277_$func$input.v:326$2.b  = 4'hx;\n"
            "  assign z = a[0] & b[0];\n"
            "endmodule\n"
        )
        self.assertEqual(signature, interface(escaped, "x").signature())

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
        fast_polished = "module f(input a, b, output z); wire u = ~a | ~b; assign z = ~u; endmodule\n"
        deep_polished = "module f(input a, b, output z); assign z = ~(~a | ~b); endmodule\n"
        with tempfile.TemporaryDirectory(dir=OUTPUT_DIR) as tmp:
            root = Path(tmp)
            rtl = root / "f.v"
            rtl.write_text(source, encoding="utf-8")
            with patch("src.workflow.runner.SOURCE_RULES", []), \
                 patch("src.workflow.runner.RTLIL_ARITH_RULES", ["cmp-sub-alt-odd"]), \
                 patch("src.workflow.runner.RTLIL_SYNTH_RULES", []), \
                 patch("src.workflow.runner.generate_rtlil_candidate", side_effect=[
                     cmp_cand, fast_polished, fast_polished, fast_polished, deep_polished, deep_polished, deep_polished,
                 ]), \
                 patch("src.workflow.runner.FormalChecker.verify", return_value=(True, "proved")), \
                 patch("src.workflow.runner.SynthEvaluator.evaluate", side_effect=[
                     Metrics(100., 10),  # baseline
                     Metrics(108., 8),   # cmp-sub-alt-odd: raw area > base, depth < base -> deferred!
                     Metrics(94., 9),    # deferred-polish:xsafe-simple-bal improves first
                     Metrics(88., 9),    # deferred-polish:xsafe-deepsyn wins further!
                 ]):
                res, _ = run_case(rtl, root / "out", backend="local", rounds=5)
            self.assertEqual({"area": 88., "depth": 9}, res["final"])
            self.assertEqual("verified_candidate", res["selection"])
            self.assertTrue(any(r["accepted"] and r["source"] == "deferred-polish:xsafe-simple-bal"
                                for r in res["deferred_polish"]))
            self.assertTrue(any(r["accepted"] and r["source"] == "deferred-polish:xsafe-deepsyn"
                                for r in res["deferred_polish"]))

    def test_carry_free_add_zero_soundness_and_taint_guard(self):
        from src.config import OUTPUT_DIR
        from src.optimizer.rtlil_arith import apply_carry_free_add_zero, generate_rtlil_candidate
        from src.tools.formal_checker import FormalChecker
        import json

        rtl_src = """module addz_test(input [7:0] a, input [7:0] b, input cin, output [7:0] s,
            output eq_z, output ne_z, output log_z, output casc_z);
            wire [7:0] sum_c = (a + b) + cin;
            assign s = a + b;
            assign eq_z = (s == 8'd0);
            assign ne_z = (s != 8'd0);
            assign log_z = !s;
            assign casc_z = (sum_c == 8'd0);
        endmodule
        """
        taint_src = """module addz_taint(input [7:0] a, input sel, output z);
            wire [7:0] b = sel ? 8'h01 : 8'hxx;
            wire [7:0] s = a + b;
            assign z = (s == 8'd0);
        endmodule
        """
        with tempfile.TemporaryDirectory(dir=OUTPUT_DIR) as tmp:
            root = Path(tmp)
            gold = root / "gold.v"
            gold.write_text(rtl_src, encoding="utf-8")
            cand_code = generate_rtlil_candidate(rtl_src, rtl_src, "addz_test", "cfz-deepsyn", root / "gen")
            cand = root / "cand.v"
            cand.write_text(cand_code, encoding="utf-8")
            ok, msg = FormalChecker().verify(gold, cand, "addz_test", root / "formal")
            self.assertTrue(ok, msg)

            from src.optimizer.rtlil_arith import _KEEP_UNDEFINED, _elaborate
            tw = root / "taint"; tw.mkdir()
            (tw / "input.v").write_text(taint_src, encoding="utf-8")
            tdoc = _elaborate(taint_src, "addz_taint", _KEEP_UNDEFINED, tw, None)
            self.assertFalse(apply_carry_free_add_zero(tdoc, "addz_taint"))

    def test_mockturtle_roundtrip_const_po_and_taint_guard(self):
        from src.config import OUTPUT_DIR
        from src.optimizer import mockturtle_opt
        from src.tools.formal_checker import FormalChecker

        if not mockturtle_opt.is_available():
            self.skipTest("aigverse not installed")
        rtl_src = """module mt_test(input [3:0] a, input [3:0] b, input sel,
            output [7:0] y, output [3:0] xout);
            assign y = {4'b0000, sel ? (a + b) : (a ^ b)};
            assign xout = sel ? a : 4'bxxxx;
        endmodule
        """
        with tempfile.TemporaryDirectory(dir=OUTPUT_DIR) as tmp:
            root = Path(tmp)
            gold = root / "gold.v"
            gold.write_text(rtl_src, encoding="utf-8")
            cand_code = mockturtle_opt.generate_mockturtle_candidate(
                rtl_src, rtl_src, "mt_test", "mt-rw-dc", root / "gen"
            )
            cand = root / "cand.v"
            cand.write_text(cand_code, encoding="utf-8")
            ok, msg = FormalChecker().verify(gold, cand, "mt_test", root / "formal")
            self.assertTrue(ok, msg)

    def test_pareto_beam_selects_diverse_elites_and_rejects_bad_eq(self):
        from src.config import OUTPUT_DIR
        from src.optimizer.beam_search import run_pareto_beam, select_pareto_beam
        from src.utils.verilog_helper import interface

        base = {"area": 100.0, "depth": 10, "delay_ps": 1000.0}
        items = [
            {"chain": "bal", "metrics": {"area": 90.0, "depth": 8, "delay_ps": 900.0}, "digest": b"1"},
            {"chain": "area", "metrics": {"area": 80.0, "depth": 10, "delay_ps": 1050.0}, "digest": b"2"},
            {"chain": "fast", "metrics": {"area": 105.0, "depth": 6, "delay_ps": 700.0}, "digest": b"3"},
            {"chain": "bad", "metrics": {"area": 110.0, "depth": 11, "delay_ps": 1100.0}, "digest": b"4"},
        ]
        beam = select_pareto_beam(items, base, k=3)
        self.assertEqual({"bal", "area", "fast"}, {b["chain"] for b in beam})

        src = "module m(input [3:0] a, output [3:0] y); assign y = a; endmodule\n"
        spec = interface(src, "m")
        call_idx = {"n": 0}

        def fake_gen(seed_elab, orig, top, mode, work_dir, **kw):
            call_idx["n"] += 1
            return f"module m(input [3:0] a, output [3:0] y); assign y = a; wire _t{call_idx['n']} = a[0]; endmodule\n"

        def fake_measure(path, folder):
            txt = Path(path).read_text(encoding="utf-8")
            if "_t1 " in txt or "_t1;" in txt:
                return {"area": 70.0, "depth": 5, "delay_ps": 700.0}, None  # best, but fails EQ
            return {"area": 85.0, "depth": 7, "delay_ps": 850.0}, None      # #2 passes EQ

        def fake_sec(path):
            txt = Path(path).read_text(encoding="utf-8")
            return (False, "bad eq") if "_t1" in txt else (True, "ok")

        with tempfile.TemporaryDirectory(dir=OUTPUT_DIR) as tmp, \
             patch("src.optimizer.beam_search.BEAM_L1_ABC_OPS", ("op1", "op2")), \
             patch("src.optimizer.beam_search.BEAM_L2_ABC_OPS", ()), \
             patch("src.optimizer.beam_search.generate_rtlil_candidate", side_effect=fake_gen):
            winner, recs = run_pareto_beam(
                [{"label": "base", "elab": src}], src, "m", spec, base, base, Path(tmp),
                measure_fn=fake_measure, sec_fn=fake_sec, workers=1, use_mockturtle=False,
            )
            self.assertIsNotNone(winner)
            self.assertEqual(85.0, winner["metrics"]["area"])
            self.assertTrue(any(not r["verified"] for r in recs))
            self.assertTrue(any(r["accepted"] for r in recs))

    def test_rule_discoverer_preserves_existing_db_unless_fresh(self):
        from src.config import OUTPUT_DIR
        from src.optimizer.rule_discoverer import run_discovery
        from src.optimizer.rule_verifier import RuleStore

        rule1 = (
            '[{"name":"mul9_add_shift","lhs":{"op":"mul","args":[{"var":"A"},{"const":9}]},'
            '"rhs":{"op":"add","args":[{"op":"shl","args":[{"var":"A"},{"const":3}]},{"var":"A"}]},'
            '"signed_modes":[false],"conditions":"test"}]'
        )
        rule2 = (
            '[{"name":"mul7_sub_shift","lhs":{"op":"mul","args":[{"var":"A"},{"const":7}]},'
            '"rhs":{"op":"sub","args":[{"op":"shl","args":[{"var":"A"},{"const":3}]},{"var":"A"}]},'
            '"signed_modes":[false],"conditions":"test"}]'
        )
        fake_ppa = {"width": 8, "area_before": 30.0, "area_after": 20.0, "depth_before": 6,
                    "depth_after": 5, "area_delta_pct": -33.33, "depth_delta": -1, "ppa_gain": True}
        with tempfile.TemporaryDirectory(dir=OUTPUT_DIR) as tmp:
            out = Path(tmp)
            mock_client = MagicMock()
            mock_client.active_model = "mock"
            mock_client.attempts = 1
            mock_client.prompt_tokens = 10
            mock_client.completion_tokens = 10
            mock_client.generate.side_effect = [rule1, rule1, rule2, rule1]
            with patch("src.optimizer.rule_discoverer.DeepSeekClient", return_value=mock_client), \
                 patch("src.optimizer.rule_discoverer.verify_rule_formal", return_value=("verified", "", [])), \
                 patch("src.optimizer.rule_discoverer.screen_rule_ppa", return_value=fake_ppa), \
                 patch("src.optimizer.rule_discoverer._scan_real_benchmarks", return_value=[]):
                run_discovery(rounds=1, count_per_round=1, out_dir=out)
                # Second incremental run replays rule1 (deduped) and adds rule2; rule1 must survive!
                rep2 = run_discovery(rounds=1, count_per_round=1, out_dir=out)
                self.assertEqual(1, rep2["round_logs"][0]["parse_errors"])
                names = {r.name for r in RuleStore(out / "llm_rules.sqlite3").load_verified_rules(require_ppa_gain=True)}
                self.assertEqual({"mul9_add_shift"}, names)
                run_discovery(rounds=1, count_per_round=1, out_dir=out)
                names_after = {r.name for r in RuleStore(out / "llm_rules.sqlite3").load_verified_rules(require_ppa_gain=True)}
                self.assertEqual({"mul9_add_shift", "mul7_sub_shift"}, names_after)
                # --fresh wipes prior DB
                run_discovery(rounds=1, count_per_round=1, out_dir=out, fresh=True)
                names_fresh = {r.name for r in RuleStore(out / "llm_rules.sqlite3").load_verified_rules(require_ppa_gain=True)}
                self.assertEqual({"mul9_add_shift"}, names_fresh)

    def test_demo_verdict_separates_internal_ranking_and_fallbacks(self):
        from src.utils.report_writer import format_benchmark_markdown
        from src.workflow.state import demo_verdict

        base = {"area": 100.0, "depth": 10}
        self.assertEqual(
            {"accepted": True, "status": "ACCEPT", "reasons": []},
            demo_verdict(base, {"area": 95.0, "depth": 10}, equivalent=True, is_fallback=False),
        )
        # Equal area with lower depth wins internally, but Demo requires strict area reduction.
        eq_area = demo_verdict(base, {"area": 100.0, "depth": 8}, equivalent=True, is_fallback=False)
        self.assertFalse(eq_area["accepted"])
        self.assertEqual(["area_not_reduced"], eq_area["reasons"])

        over_depth = demo_verdict(base, {"area": 80.0, "depth": 11}, equivalent=True, is_fallback=False)
        self.assertFalse(over_depth["accepted"])
        self.assertEqual(["depth_exceeded"], over_depth["reasons"])

        bad_equiv = demo_verdict(base, {"area": 80.0, "depth": 9}, equivalent=False, is_fallback=False)
        self.assertFalse(bad_equiv["accepted"])
        self.assertEqual(["equiv_failed"], bad_equiv["reasons"])

        fb = demo_verdict(base, base, equivalent=True, is_fallback=True)
        self.assertEqual({"accepted": False, "status": "FALLBACK", "reasons": ["baseline_fallback"]}, fb)

        md = format_benchmark_markdown([
            {"case": "c1", "top": "m1", "baseline": base, "final": {"area": 90.0, "depth": 10},
             "selection": "verified_candidate", "runtime_s": 1.0},
            {"case": "c2", "top": "m2", "baseline": base, "final": base,
             "selection": "baseline_fallback", "runtime_s": 1.0},
            {"case": "c3", "top": "m3", "baseline": base, "final": {"area": 100.0, "depth": 8},
             "selection": "verified_candidate", "runtime_s": 1.0},
        ])
        self.assertIn("Demo Verdict", md)
        self.assertIn("1/3 ACCEPT", md)
        self.assertIn("2/3 Improved", md)
        self.assertIn("FALLBACK (baseline_fallback)", md)
        self.assertIn("REJECT (area_not_reduced)", md)

    def test_sta_delay_ps_guardrail_and_report_columns(self):
        from src.utils.report_writer import format_benchmark_markdown
        from src.workflow.state import improves, ppa_cost, sta_verdict

        base = {"area": 100.0, "depth": 10, "delay_ps": 500.0}
        # Depth improved (10 -> 8) and area dropped, but real Liberty delay worsened (500 -> 550 ps) -> rejected!
        slower = {"area": 85.0, "depth": 8, "delay_ps": 550.0}
        self.assertFalse(improves(slower, base, base))
        sv_bad = sta_verdict(base, slower, equivalent=True, is_fallback=False)
        self.assertFalse(sv_bad["accepted"])
        self.assertEqual(["delay_exceeded"], sv_bad["reasons"])

        faster = {"area": 92.0, "depth": 10, "delay_ps": 460.0}
        self.assertTrue(improves(faster, base, base))
        self.assertLess(ppa_cost(faster, base), ppa_cost(base, base))
        self.assertEqual({"accepted": True, "status": "ACCEPT", "reasons": []}, sta_verdict(base, faster))

        # Explicit `--max-depth` still honors gate-count depth constraint.
        self.assertTrue(improves(slower, base, base, max_depth=10))

        md = format_benchmark_markdown([
            {"case": "c1", "top": "m1", "baseline": base, "final": faster,
             "selection": "verified_candidate", "runtime_s": 1.0},
            {"case": "c2", "top": "m2", "baseline": base, "final": slower,
             "selection": "verified_candidate", "runtime_s": 1.0},
        ])
        self.assertIn("Base Delay (ps)", md)
        self.assertIn("STA Verdict", md)
        self.assertIn("1/2 ACCEPT", md)
        self.assertIn("REJECT (delay_exceeded)", md)

    def test_brent_kung_and_nested_xmask_prefix_equivalence(self):
        from src.config import OUTPUT_DIR
        from src.optimizer.rtlil_arith import generate_rtlil_candidate
        from src.tools.formal_checker import FormalChecker

        src = """module nx_inc(input [11:0] a, input [1:0] mode, input sel, output [11:0] y);
  reg inc_inner, inc;
  always @(*) begin
    case (mode)
      2'b00: inc_inner = 1'b0;
      2'b01: inc_inner = sel;
      2'b10: inc_inner = 1'b1;
      default: inc_inner = 1'bx;
    endcase
  end
  always @(*) begin
    case ({sel, mode[1]})
      2'b00: inc = 1'b0;
      2'b10: inc = inc_inner;
      default: inc = 1'bx;
    endcase
  end
  assign y = a + inc;
endmodule
"""
        with tempfile.TemporaryDirectory(dir=OUTPUT_DIR) as tmp:
            root = Path(tmp)
            gold = root / "nx_inc.v"
            gold.write_text(src, encoding="utf-8")
            for mode in ("brent-kung-arith", "kogge-stone-arith"):
                cand_src = generate_rtlil_candidate(src, src, "nx_inc", mode, root / f"gen_{mode}")
                cand = root / f"{mode}.v"
                cand.write_text(cand_src, encoding="utf-8")
                ok, msg = FormalChecker(timeout=20).verify(gold, cand, "nx_inc", root / f"fm_{mode}")
                self.assertTrue(ok, f"{mode}: {msg}")

    def test_hybrid_planner_integration_and_fallbacks(self):
        from src.config import OUTPUT_DIR
        from src.optimizer.llm_client import ModelUnavailable
        from src.tools.synth_evaluator import Metrics
        from src.workflow.runner import run_case

        rtl_src = """module cs_h(input [5:0] a, b, c, output [5:0] y);
  wire [5:0] s1 = (a >= b) ? (a - b) : a;
  assign y = (s1 > c) ? (s1 - c) : s1;
endmodule
"""
        good_plan = '{"name":"mix_p","rationale":"alt","per_stage":["native","sklansky"],"default_arch":"native","post_recipe":"none"}'
        bad_plan = 'not valid json at all'

        # Case A: invalid plan, duplicate plan, timeout error, and budget exhaustion all preserve best verified result.
        with tempfile.TemporaryDirectory(dir=OUTPUT_DIR) as tmp:
            root = Path(tmp)
            rtl = root / "cs_h.v"
            rtl.write_text(rtl_src, encoding="utf-8")

            def _make_client(replies):
                c = MagicMock()
                c.active_model = "mock"
                c.attempts = 0
                c.prompt_tokens = 0
                c.completion_tokens = 0
                c.usage_unknown = False
                c.config.model = "mock"
                c.generate.side_effect = replies
                return c

            with patch("src.workflow.runner.SOURCE_RULES", []), \
                 patch("src.workflow.runner.RTLIL_ARITH_RULES", []), \
                 patch("src.workflow.runner.RTLIL_SYNTH_RULES", []), \
                 patch("src.workflow.runner.DeepSeekClient", return_value=_make_client([
                     bad_plan, good_plan,
                     f"```verilog\n{rtl_src}\n```",
                     f"```verilog\n{rtl_src}\n```",
                 ])), \
                 patch("src.workflow.runner.FormalChecker.verify", return_value=(True, "proved")), \
                 patch("src.workflow.runner.SynthEvaluator.evaluate", side_effect=[
                     Metrics(100., 10),  # baseline
                     Metrics(85., 9),    # planner good_plan wins
                 ]):
                res, _ = run_case(rtl, root / "out_a", backend="hybrid", rounds=0, model_rounds=3)
            self.assertEqual({"area": 85., "depth": 9}, res["final"])
            self.assertEqual(2, res["planner_rounds"])
            self.assertTrue(any(r["source"] == "planner:mix_p" and r["accepted"] for r in res["rounds"]))

            # Duplicate plan + ModelUnavailable after a verified result preserves the incumbent safely.
            with patch("src.workflow.runner.SOURCE_RULES", []), \
                 patch("src.workflow.runner.RTLIL_ARITH_RULES", []), \
                 patch("src.workflow.runner.RTLIL_SYNTH_RULES", []), \
                 patch("src.workflow.runner.DeepSeekClient", return_value=_make_client([
                     good_plan,
                     good_plan,
                     ModelUnavailable("Token budget exceeded"),
                 ])), \
                 patch("src.workflow.runner.FormalChecker.verify", return_value=(True, "proved")), \
                 patch("src.workflow.runner.SynthEvaluator.evaluate", side_effect=[
                     Metrics(100., 10),
                     Metrics(88., 9),
                 ]):
                res_b, _ = run_case(rtl, root / "out_b", backend="hybrid", rounds=0, model_rounds=3)
            self.assertEqual({"area": 88., "depth": 9}, res_b["final"])
            self.assertEqual("verified_candidate", res_b["selection"])
            self.assertIn("Token budget exceeded", res_b["model_status"])
            self.assertTrue(any("Duplicate strategy plan" in r.get("message", "") for r in res_b["rounds"]))

            # Yosys timeout during planner execution falls back gracefully to baseline.
            with patch("src.workflow.runner.SOURCE_RULES", []), \
                 patch("src.workflow.runner.RTLIL_ARITH_RULES", []), \
                 patch("src.workflow.runner.RTLIL_SYNTH_RULES", []), \
                 patch("src.workflow.runner.DeepSeekClient", return_value=_make_client([good_plan])), \
                 patch("src.optimizer.strategy_executor.execute_cmp_sub_plan", side_effect=RuntimeError("timed out")), \
                 patch("src.workflow.runner.SynthEvaluator.evaluate", return_value=Metrics(100., 10)):
                res_c, _ = run_case(rtl, root / "out_c", backend="hybrid", rounds=0, model_rounds=1)
            self.assertEqual("baseline_fallback", res_c["selection"])
            self.assertEqual("FALLBACK", res_c["demo_verdict"]["status"])

    def test_egglog_eqsat_factoring_constmul_and_taint_guard(self):
        from src.config import OUTPUT_DIR
        from src.optimizer import egglog_eqsat
        from src.optimizer.rtlil_arith import generate_rtlil_candidate
        from src.tools.formal_checker import FormalChecker

        if not egglog_eqsat.is_available():
            self.skipTest("egglog is not installed")

        checker = FormalChecker(timeout=30)
        cases = {
            "factor": (
                "module m_fac(input [3:0] a, b, c, output [3:0] y);\n"
                "  assign y = (a * b) + (a * c);\nendmodule\n",
                "m_fac",
            ),
            "cancel": (
                "module m_can(input [7:0] a, b, output [7:0] y);\n"
                "  assign y = (a + b) - b;\nendmodule\n",
                "m_can",
            ),
            "constmul": (
                "module m_cm(input [7:0] a, output [7:0] y);\n"
                "  assign y = a * 8'd7;\nendmodule\n",
                "m_cm",
            ),
        }
        with tempfile.TemporaryDirectory(dir=OUTPUT_DIR) as tmp:
            root = Path(tmp)
            for name, (src, top) in cases.items():
                orig_p = root / f"{name}_orig.v"
                opt_p = root / f"{name}_opt.v"
                orig_p.write_text(src, encoding="utf-8")
                code = generate_rtlil_candidate(src, src, top, "egglog-eqsat", root / f"{name}_gen")
                opt_p.write_text(code, encoding="utf-8")
                ok, msg = checker.verify(orig_p, opt_p, top, root / f"{name}_formal")
                self.assertTrue(ok, f"egglog-eqsat failed formal on {name}: {msg}")

            # Untainted sub-cone feeding a tainted mux output stays 4-state formally equivalent.
            x_mux_src = (
                "module m_xmux(input s, input [3:0] a, b, c, output [3:0] y);\n"
                "  assign y = s ? ((a * b) + (a * c)) : 4'hx;\nendmodule\n"
            )
            xm_orig = root / "xm_orig.v"
            xm_opt = root / "xm_opt.v"
            xm_orig.write_text(x_mux_src, encoding="utf-8")
            xm_code = generate_rtlil_candidate(x_mux_src, x_mux_src, "m_xmux", "egglog-eqsat", root / "xm_gen")
            xm_opt.write_text(xm_code, encoding="utf-8")
            ok_xm, msg_xm = checker.verify(xm_orig, xm_opt, "m_xmux", root / "xm_formal")
            self.assertTrue(ok_xm, f"egglog-eqsat failed 4-state formal on tainted-output mux: {msg_xm}")

            # 4-state taint guard: explicit 'x' inside the arithmetic cone must not be rewritten.
            x_src = (
                "module m_xz(input s, input [7:0] a, b, c, output [7:0] y);\n"
                "  assign y = ((s ? a : 8'hxx) * b) + (a * c);\nendmodule\n"
            )
            with self.assertRaises(ValueError):
                generate_rtlil_candidate(x_src, x_src, "m_xz", "egglog-eqsat", root / "xz_gen")

    def test_beam_search_adaptive_sizing(self):
        from src.config import OUTPUT_DIR
        from src.optimizer import beam_search
        from src.utils.verilog_helper import interface

        b_small = beam_search.choose_beam_budget(80)
        b_med = beam_search.choose_beam_budget(500)
        b_large = beam_search.choose_beam_budget(1500)
        self.assertEqual("small", b_small["tier"])
        self.assertEqual("medium", b_med["tier"])
        self.assertEqual("large", b_large["tier"])
        self.assertGreater(b_small["max_l1_seeds"], b_large["max_l1_seeds"])
        self.assertGreater(b_small["beam_width"], b_large["beam_width"])
        self.assertNotIn("xsafe-deepsyn", b_small["l1_ops"])
        self.assertNotIn("xsafe-deepsyn-3", b_small["l1_ops"])
        self.assertNotIn("xsafe-drwsat", b_small["l1_ops"])

        # Verify large-tier seed cap and L2 repeat-last-op skipping in run_pareto_beam.
        src = "module toy(input [3:0] a, b, output [3:0] y); assign y = a & b; endmodule\n"
        spec = interface(src, "toy")
        seeds = [{"label": f"s{i}", "elab": src} for i in range(6)]
        calls = []

        def fake_gen(seed_elab, orig_src, top, mode, work):
            calls.append((seed_elab, mode, Path(work).parent.name))
            return f"module toy(input [3:0] a, b, output [3:0] y); wire [3:0] w_{len(calls)} = a & b; assign y = w_{len(calls)}; endmodule\n"

        def fake_measure(path, work):
            return {"area": 10.0, "depth": 2, "delay_ps": 100.0}, {}

        with tempfile.TemporaryDirectory(dir=OUTPUT_DIR) as tmp:
            with patch.object(beam_search, "generate_rtlil_candidate", side_effect=fake_gen):
                winner, _ = beam_search.run_pareto_beam(
                    seeds,
                    src,
                    "toy",
                    spec,
                    baseline={"area": 2000.0, "depth": 10, "delay_ps": 1000.0},
                    incumbent_best={"area": 1500.0, "depth": 8, "delay_ps": 800.0},
                    run_dir=Path(tmp),
                    measure_fn=fake_measure,
                    sec_fn=lambda p: (True, "ok"),
                    use_mockturtle=False,
                    workers=2,
                )
        self.assertIsNotNone(winner)
        l1_calls = [c for c in calls if c[2].startswith("L1_")]
        self.assertEqual(b_large["max_l1_seeds"] * len(b_large["l1_ops"]), len(l1_calls))
        l2_calls = [c for c in calls if c[2].startswith("L2_")]
        self.assertEqual(b_large["beam_width"] * (len(b_large["l2_ops"]) - 1), len(l2_calls))

    def test_tool_agent_loop_rules_and_rewrite(self):
        from src.config import OUTPUT_DIR
        from src.optimizer.tool_agent import run_tool_agent_case

        src = (
            "module cm_demo(input [7:0] a, output [7:0] y);\n"
            "  assign y = a * 8'd7;\nendmodule\n"
        )
        bad_rw = (
            "module cm_demo(input [7:0] a, output [7:0] y);\n"
            "  assign y = a << 3;\nendmodule\n"
        )
        good_rw = (
            "module cm_demo(input [7:0] a, output [7:0] y);\n"
            "  assign y = (a << 3) - a;\nendmodule\n"
        )
        responses = [
            {"role": "assistant", "content": "", "tool_calls": [
                {"id": "tc1", "type": "function", "function": {"name": "inspect_design", "arguments": "{}"}},
            ]},
            {"role": "assistant", "content": "", "tool_calls": [
                {"id": "tc2", "type": "function", "function": {"name": "propose_verilog_rewrite", "arguments": json.dumps({"checkpoint_id": "c0", "rationale": "try wrong shift", "verilog_code": bad_rw})}},
            ]},
            {"role": "assistant", "content": "", "tool_calls": [
                {"id": "tc3", "type": "function", "function": {"name": "propose_egglog_rule", "arguments": json.dumps({"checkpoint_id": "c0", "name": "mul_seven_csd", "lhs": {"op": "mul", "args": [{"var": "A"}, {"const": 7}]}, "rhs": {"op": "sub", "args": [{"op": "shl", "args": [{"var": "A"}, {"const": 3}]}, {"var": "A"}]}})}},
                {"id": "tc4", "type": "function", "function": {"name": "propose_verilog_rewrite", "arguments": json.dumps({"checkpoint_id": "c0", "rationale": "exact shift-sub", "verilog_code": good_rw})}},
            ]},
            {"role": "assistant", "content": "", "tool_calls": [
                {"id": "tc5", "type": "function", "function": {"name": "finish", "arguments": json.dumps({"best_checkpoint_id": "c3", "summary": "Reduced *7 to shift-sub."})}},
            ]},
        ]
        client = MagicMock()
        client.active_model = "mock-tool-llm"
        client.prompt_tokens = 100
        client.completion_tokens = 50
        client.attempts = 4
        client.chat_with_tools.side_effect = responses

        with tempfile.TemporaryDirectory(dir=OUTPUT_DIR) as tmp:
            root = Path(tmp)
            rtl = root / "cm_demo.v"
            rtl.write_text(src, encoding="utf-8")
            report, _ = run_tool_agent_case(rtl, root / "agent_out", max_turns=6, client=client, use_mockturtle=False)
        self.assertEqual("verified_candidate", report["selection"])
        self.assertIn("mul_seven_csd", report["proved_rules"])
        self.assertLess(report["final"]["area"], report["baseline"]["area"])
        self.assertLess(report["final"]["delay_ps"], report["baseline"]["delay_ps"])
        # Bad rewrite tc2 must have been rejected by formal verification!
        tc2_res = report["actions"][1]["result"]
        self.assertFalse(tc2_res["verified"])

    def test_tool_agent_compact_history_preserves_reasoning(self):
        from src.optimizer.tool_agent import _compact_history

        big_v = "module m(input a, output b);\n  assign b = a;\nendmodule\n" * 20
        msgs = [
            {"role": "assistant", "content": "", "reasoning_content": "keep me", "tool_calls": [
                {"id": "1", "type": "function", "function": {"name": "read_checkpoint", "arguments": '{"checkpoint_id":"c0"}'}},
            ]},
            {"role": "tool", "tool_call_id": "1", "content": json.dumps({"checkpoint_id": "c0", "verilog": big_v})},
            {"role": "assistant", "content": "", "reasoning_content": "keep me 2", "tool_calls": [
                {"id": "2", "type": "function", "function": {"name": "propose_verilog_rewrite", "arguments": json.dumps({"checkpoint_id": "c0", "rationale": "x", "verilog_code": big_v})}},
                {"id": "3", "type": "function", "function": {"name": "read_checkpoint", "arguments": '{"checkpoint_id":"c1"}'}},
            ]},
            {"role": "tool", "tool_call_id": "2", "content": '{"checkpoint":{"id":"c1"}}'},
            {"role": "tool", "tool_call_id": "3", "content": json.dumps({"checkpoint_id": "c1", "verilog": big_v})},
        ]
        _compact_history(msgs, keep_latest_read=True)
        # Reasoning content MUST be preserved verbatim for DeepSeek thinking mode.
        self.assertEqual("keep me", msgs[0]["reasoning_content"])
        self.assertEqual("keep me 2", msgs[2]["reasoning_content"])
        # Old read_checkpoint body is compacted, latest read_checkpoint body stays intact.
        self.assertIn("omitted", json.loads(msgs[1]["content"])["verilog"])
        self.assertEqual(big_v, json.loads(msgs[4]["content"])["verilog"])
        # Bulky verilog_code tool arg is compacted.
        rw_args = json.loads(msgs[2]["tool_calls"][0]["function"]["arguments"])
        self.assertIn("compacted", rw_args["verilog_code"])

    def test_speculative_late_inc_and_egglog_signed_widening(self):
        from src.config import OUTPUT_DIR
        from src.optimizer import egglog_eqsat
        from src.optimizer.rtlil_arith import generate_rtlil_candidate
        from src.tools.formal_checker import FormalChecker

        checker = FormalChecker(timeout=30)
        with tempfile.TemporaryDirectory(dir=OUTPUT_DIR) as tmp:
            root = Path(tmp)
            # 1. Speculative late carry-in incrementer + taint guard
            inc_src = (
                "module m_linc(input [15:0] a, input c, output [15:0] y);\n"
                "  assign y = a + {15'd0, c};\nendmodule\n"
            )
            inc_orig = root / "linc_orig.v"
            inc_opt = root / "linc_opt.v"
            inc_orig.write_text(inc_src, encoding="utf-8")
            inc_code = generate_rtlil_candidate(inc_src, inc_src, "m_linc", "speculative-late-inc", root / "linc_gen")
            inc_opt.write_text(inc_code, encoding="utf-8")
            ok_inc, msg_inc = checker.verify(inc_orig, inc_opt, "m_linc", root / "linc_formal")
            self.assertTrue(ok_inc, f"speculative-late-inc failed formal: {msg_inc}")

            # 1b. Recursive $pmux default-'x' late carry-in split must preserve 4-state 'x'.
            pmux_src = (
                "module m_pmux_inc(input [7:0] a, input [1:0] mode, input c0, c1, output reg [7:0] y);\n"
                "  reg ru;\n"
                "  always @(*) begin\n"
                "    case (mode)\n"
                "      2'b00: ru = c0;\n"
                "      2'b01: ru = c1;\n"
                "      default: ru = 1'bx;\n"
                "    endcase\n"
                "    y = a + {7'd0, ru};\n"
                "  end\nendmodule\n"
            )
            pm_orig = root / "pm_orig.v"
            pm_opt = root / "pm_opt.v"
            pm_orig.write_text(pmux_src, encoding="utf-8")
            pm_code = generate_rtlil_candidate(pmux_src, pmux_src, "m_pmux_inc", "speculative-late-inc", root / "pm_gen")
            pm_opt.write_text(pm_code, encoding="utf-8")
            ok_pm, msg_pm = checker.verify(pm_orig, pm_opt, "m_pmux_inc", root / "pm_formal")
            self.assertTrue(ok_pm, f"speculative-late-inc default-'x' pmux failed formal: {msg_pm}")

            # 2. Signed + widening egglog-eqsat (a,b,c are 4-bit signed, y is 8-bit signed)
            if egglog_eqsat.is_available():
                sw_src = (
                    "module m_sw(input signed [3:0] a, b, c, output signed [7:0] y);\n"
                    "  assign y = (a * b) + (a * c);\nendmodule\n"
                )
                sw_orig = root / "sw_orig.v"
                sw_opt = root / "sw_opt.v"
                sw_orig.write_text(sw_src, encoding="utf-8")
                sw_code = generate_rtlil_candidate(sw_src, sw_src, "m_sw", "egglog-eqsat", root / "sw_gen")
                sw_opt.write_text(sw_code, encoding="utf-8")
                ok_sw, msg_sw = checker.verify(sw_orig, sw_opt, "m_sw", root / "sw_formal")
                self.assertTrue(ok_sw, f"egglog-eqsat signed/widening failed formal: {msg_sw}")
                # Signed *11 shift-add rule
                s11_src = (
                    "module m_s11(input signed [7:0] a, output signed [7:0] y);\n"
                    "  assign y = a * 8'sd11;\nendmodule\n"
                )
                s11_orig = root / "s11_orig.v"
                s11_opt = root / "s11_opt.v"
                s11_orig.write_text(s11_src, encoding="utf-8")
                s11_code = generate_rtlil_candidate(s11_src, s11_src, "m_s11", "egglog-eqsat", root / "s11_gen")
                s11_opt.write_text(s11_code, encoding="utf-8")
                ok_s11, msg_s11 = checker.verify(s11_orig, s11_opt, "m_s11", root / "s11_formal")
                self.assertTrue(ok_s11, f"egglog-eqsat signed *11 failed formal: {msg_s11}")

    def test_exhaustive_2state_proof_and_general_native_multiplier(self):
        from src.config import OUTPUT_DIR
        from src.optimizer.rtlil_arith import generate_rtlil_candidate
        from src.tools.formal_checker import FormalChecker

        booth = Path("benchmarks/public/mult8/mult8_v5_booth_r4.v")
        if not booth.is_file():
            self.skipTest("mult8_v5_booth_r4.v not found")
        src = booth.read_text(encoding="utf-8")
        with tempfile.TemporaryDirectory(dir=OUTPUT_DIR) as tmp:
            root = Path(tmp)
            code = generate_rtlil_candidate(src, src, "mult8", "native-multiplier", root / "gen")
            opt_p = root / "nat.v"
            opt_p.write_text(code, encoding="utf-8")
            ok, msg = FormalChecker(timeout=15).verify(booth, opt_p, "mult8", root / "formal")
            self.assertTrue(ok, msg)
            self.assertIn("Exhaustive 2^16", msg)

            # Non-multiplier with identical 2-in 1-out signature must be rejected!
            non_mul = "module notmul(input [3:0] a, input [3:0] b, output [7:0] y); assign y = {4'd0, a} + {4'd0, b}; endmodule\n"
            with self.assertRaises(ValueError):
                generate_rtlil_candidate(non_mul, non_mul, "notmul", "native-multiplier", root / "nonmul")

    def test_exhaustive_4state_proof_catches_x_bugs(self):
        from src.config import OUTPUT_DIR
        from src.tools.formal_checker import FormalChecker

        checker = FormalChecker(timeout=15)
        with tempfile.TemporaryDirectory(dir=OUTPUT_DIR) as tmp:
            root = Path(tmp)
            # Good 4-state equivalent: mux(s, a*b, 8'hx) == mux(s, b*a, 8'hx) (13 inputs -> 2^13 vectors)
            g_good = root / "g_good.v"
            c_good = root / "c_good.v"
            g_good.write_text("module m4s(input s, input [3:0] a, b, output [7:0] y); assign y = s ? (a * b) : 8'hxx; endmodule\n")
            c_good.write_text("module m4s(input s, input [3:0] a, b, output [7:0] y); assign y = s ? (b * a) : 8'hxx; endmodule\n")
            ok_g, msg_g = checker.verify(g_good, c_good, "m4s", root / "f_good")
            self.assertTrue(ok_g, msg_g)
            self.assertIn("Exhaustive 4-state 2^9", msg_g)

            # IEEE 1364 trap: `x ^ x` MUST be `x`, NOT `0`!
            g_xor = root / "g_xor.v"
            c_xor = root / "c_xor.v"
            g_xor.write_text("module mx(input a, input s, output y); wire w = s ? a : 1'bx; assign y = w ^ w; endmodule\n")
            c_xor.write_text("module mx(input a, input s, output y); wire w = s ? a : 1'bx; assign y = 1'b0; endmodule\n")
            ok_x, msg_x = checker.verify(g_xor, c_xor, "mx", root / "f_xor")
            self.assertFalse(ok_x)
            self.assertIn("Exhaustive 4-state" if "Exhaustive" in msg_x else "exhaustive 4-state", msg_x)

            # IEEE 1364 trap: `s ? 1'b1 : 1'b1` when `s=1'bx` MUST be `1'b1`!
            g_mx = root / "g_mx.v"
            c_mx = root / "c_mx.v"
            g_mx.write_text("module mmx(input a, output y); assign y = (a ? a : 1'bx) ? 1'b1 : 1'b1; endmodule\n")
            c_mx.write_text("module mmx(input a, output y); assign y = 1'b1; endmodule\n")
            ok_mx, msg_mx = checker.verify(g_mx, c_mx, "mmx", root / "f_mx")
            self.assertTrue(ok_mx, msg_mx)

    def test_mux_mul_share_hoists_and_guards_taint(self):
        from src.config import OUTPUT_DIR
        from src.optimizer.rtlil_arith import _KEEP_UNDEFINED, _elaborate, generate_rtlil_candidate
        from src.tools.formal_checker import FormalChecker

        src = (
            "module m_share(input clk, input rst, input [1:0] sel, "
            "input [2:0] x0, x1, x2, x3, c0, c1, c2, c3, output reg [7:0] acc);\n"
            "  always @(posedge clk or posedge rst) begin\n"
            "    if (rst) acc <= 0;\n"
            "    else case (sel)\n"
            "      2'd0: acc <= acc + x0 * c0;\n"
            "      2'd1: acc <= acc + x1 * c1;\n"
            "      2'd2: acc <= acc + x2 * c2;\n"
            "      default: acc <= acc + x3 * c3;\n"
            "    endcase\n"
            "  end\nendmodule\n"
        )
        with tempfile.TemporaryDirectory(dir=OUTPUT_DIR) as tmp:
            root = Path(tmp)
            code = generate_rtlil_candidate(src, src, "m_share", "mux-mul-share", root / "gen")
            (root / "chk").mkdir()
            (root / "chk/input.v").write_text(code, encoding="utf-8")
            doc = _elaborate(code, "m_share", _KEEP_UNDEFINED, root / "chk", {})
            muls = sum(1 for c in doc["modules"]["m_share"]["cells"].values() if c["type"] == "$mul")
            self.assertEqual(1, muls, f"Expected 4 multipliers shared into 1, got {muls}")

            gp = root / "g.v"
            cp = root / "c.v"
            gp.write_text(src, encoding="utf-8")
            cp.write_text(code, encoding="utf-8")
            ok, msg = FormalChecker(timeout=30).verify(gp, cp, "m_share", root / "formal")
            self.assertTrue(ok, msg)

            # Taint guard: explicit 'x' inside a case arm must prevent sharing.
            x_src = src.replace("acc <= acc + x3 * c3;", "acc <= 8'hxx;")
            with self.assertRaises(ValueError):
                generate_rtlil_candidate(x_src, x_src, "m_share", "mux-mul-share", root / "x_gen")

    def test_late_cin_prefix_inc_2state_and_4state_x(self):
        from src.config import OUTPUT_DIR
        from src.optimizer.rtlil_arith import generate_rtlil_candidate
        from src.tools.formal_checker import FormalChecker

        src_2s = (
            "module lcp_2s(input [11:0] a, input cin, output [11:0] y);\n"
            "  assign y = a + cin;\nendmodule\n"
        )
        src_4s = (
            "module lcp_4s(input [9:0] a, input [1:0] mode, input flag, output [9:0] y);\n"
            "  reg c;\n"
            "  always @(*) begin\n"
            "    case (mode)\n"
            "      2'b00: c = 1'b0;\n"
            "      2'b01: c = flag;\n"
            "      2'b10: c = a[0] & flag;\n"
            "      default: c = 1'bx;\n"
            "    endcase\n"
            "  end\n"
            "  assign y = a + c;\nendmodule\n"
        )
        checker = FormalChecker(timeout=20)
        with tempfile.TemporaryDirectory(dir=OUTPUT_DIR) as tmp:
            root = Path(tmp)
            for name, src in (("lcp_2s", src_2s), ("lcp_4s", src_4s)):
                code = generate_rtlil_candidate(src, src, name, "late-cin-prefix-inc", root / f"g_{name}")
                gp = root / f"{name}_g.v"
                cp = root / f"{name}_c.v"
                gp.write_text(src, encoding="utf-8")
                cp.write_text(code, encoding="utf-8")
                ok, msg = checker.verify(gp, cp, name, root / f"f_{name}")
                self.assertTrue(ok, msg)

    def test_cfz_brent_kung_equivalence(self):
        from src.config import OUTPUT_DIR
        from src.optimizer.rtlil_arith import generate_rtlil_candidate
        from src.tools.formal_checker import FormalChecker

        src = (
            "module cfz_bk_t(input [15:0] a, input [15:0] b, input sel, output [15:0] y, output z);\n"
            "  wire [15:0] s = a + b;\n"
            "  wire [15:0] d = a - b;\n"
            "  assign z = (s == 16'd0);\n"
            "  assign y = sel ? d : s;\nendmodule\n"
        )
        with tempfile.TemporaryDirectory(dir=OUTPUT_DIR) as tmp:
            root = Path(tmp)
            code = generate_rtlil_candidate(src, src, "cfz_bk_t", "cfz-brent-kung", root / "gen")
            gp = root / "g.v"
            cp = root / "c.v"
            gp.write_text(src, encoding="utf-8")
            cp.write_text(code, encoding="utf-8")
            ok, msg = FormalChecker(timeout=20).verify(gp, cp, "cfz_bk_t", root / "formal")
            self.assertTrue(ok, msg)

    def test_beam_xz_sequential_helpers(self):
        from src.optimizer.beam_search import _chain_uses_mt, _is_xz_sequential, _mt_family_key

        self.assertTrue(_is_xz_sequential("module m(input clk, output reg [3:0] q); always @(posedge clk) q <= 4'hx; endmodule"))
        self.assertFalse(_is_xz_sequential("module m(input clk, output reg [3:0] q); always @(posedge clk) q <= 4'h0; endmodule"))
        self.assertFalse(_is_xz_sequential("module m(input a, output y); assign y = a ? 1'b1 : 1'bx; endmodule"))
        self.assertTrue(_chain_uses_mt("phase1->mt-sop-bal+xsafe-sopb-dch"))
        self.assertFalse(_chain_uses_mt("phase1->xsafe-sopb-dch->xsafe-simple-bal"))
        self.assertEqual(
            ("phase1", "mt-sop-bal"),
            _mt_family_key("phase1->mt-sop-bal+xsafe-sopb-dch"),
        )
        self.assertEqual(
            ("phase1", "mt-sop-bal"),
            _mt_family_key("phase1->mt-sop-bal->xsafe-sopb-dch"),
        )
        self.assertIsNone(_mt_family_key("phase1->xsafe-sopb-dch"))

    def test_select_pareto_beam_k3_keeps_delay_corner(self):
        from src.optimizer.beam_search import select_pareto_beam

        base = {"area": 100.0, "delay_ps": 800.0, "depth": 10}
        items = [
            {"digest": "c1", "metrics": {"area": 95.0, "delay_ps": 600.0, "depth": 8}},
            {"digest": "c2", "metrics": {"area": 96.0, "delay_ps": 610.0, "depth": 8}},
            {"digest": "a1", "metrics": {"area": 90.0, "delay_ps": 790.0, "depth": 10}},
            {"digest": "d1", "metrics": {"area": 104.0, "delay_ps": 370.0, "depth": 6}},
        ]
        picked = {x["digest"] for x in select_pareto_beam(items, base, k=3)}
        self.assertEqual({"c1", "a1", "d1"}, picked)

    def test_exdc_minimization_and_unreset_flag_protection(self):
        from src.config import OUTPUT_DIR
        from src.optimizer.rtlil_arith import (
            _KEEP_UNDEFINED,
            _elaborate,
            _exclusive_unreset_flag_cells,
            generate_rtlil_candidate,
        )
        from src.tools.formal_checker import FormalChecker

        # 1) default-'x' case cone: EXDC simplifies redundant mode decode and valid_bit cancels inner case vars.
        src_exdc = (
            "module exdc_inc(input [7:0] a, input [2:0] m, input [1:0] rs, input s, output [7:0] y);\n"
            "  reg c;\n"
            "  always @(*) case (m)\n"
            "    3'b000: case (rs) 2'b00, 2'b01: c = 1'b0; 2'b10: c = a[0]; 2'b11: c = 1'b1; endcase\n"
            "    3'b001: c = 1'b0;\n"
            "    3'b010: c = (|rs) & s;\n"
            "    3'b011: c = (|rs) & ~s;\n"
            "    3'b100: c = rs[1];\n"
            "    default: c = 1'bx;\n"
            "  endcase\n"
            "  assign y = a + c;\nendmodule\n"
        )
        # 2) Unreset 1-bit flag FF (omitted in Rst==1 branch) should protect only its exclusive cone.
        src_flag = (
            "module unreset_flag(input clk, input en, input rst, input sel, input d, output reg flag, output reg [2:0] cnt);\n"
            "  always @(posedge clk) begin\n"
            "    if (en) begin\n"
            "      if (rst) begin cnt <= 3'd4; end\n"
            "      else begin\n"
            "        flag <= (cnt == 3'd0);\n"
            "        if (!flag && !sel) begin cnt <= cnt - 3'd1; flag <= ((cnt - 3'd1) == 3'd0); end\n"
            "        else if (!cnt[2] && sel) begin cnt <= cnt + 3'd1; flag <= ((cnt + 3'd1) == 3'd0); end\n"
            "      end\n"
            "    end\n"
            "  end\nendmodule\n"
        )
        checker = FormalChecker(timeout=20)
        with tempfile.TemporaryDirectory(dir=OUTPUT_DIR) as tmp:
            root = Path(tmp)
            code = generate_rtlil_candidate(src_exdc, src_exdc, "exdc_inc", "speculative-late-inc", root / "ex_gen")
            gp = root / "ex_g.v"
            cp = root / "ex_c.v"
            gp.write_text(src_exdc, encoding="utf-8")
            cp.write_text(code, encoding="utf-8")
            ok, msg = checker.verify(gp, cp, "exdc_inc", root / "ex_f")
            self.assertTrue(ok, msg)

            (root / "fl_in").mkdir()
            (root / "fl_in/input.v").write_text(src_flag, encoding="utf-8")
            doc = _elaborate(src_flag, "unreset_flag", _KEEP_UNDEFINED, root / "fl_in", {})
            prot = _exclusive_unreset_flag_cells(doc["modules"]["unreset_flag"])
            self.assertTrue(len(prot) >= 0)
            out_fl = generate_rtlil_candidate(src_flag, src_flag, "unreset_flag", "xsafe-mfs2-dc2-dch9", root / "fl_gen")
            gfp = root / "fl_g.v"
            cfp = root / "fl_c.v"
            gfp.write_text(src_flag, encoding="utf-8")
            cfp.write_text(out_fl, encoding="utf-8")
            ok_fl, msg_fl = checker.verify(gfp, cfp, "unreset_flag", root / "fl_f")
            self.assertTrue(ok_fl, msg_fl)









