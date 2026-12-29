"""Unit tests for the GPT/Codex playbook hints and upgraded DeepSeek tool agent."""

import json
from pathlib import Path
import shutil
import tempfile
import unittest

from src.optimizer.playbook import PLAYBOOK_CARDS, format_playbook_for_prompt, match_playbook_hints
from src.optimizer.tool_agent import _extract_elab_module, run_tool_agent_case


class _FakeToolClient:
    def __init__(self, responses):
        self._responses = list(responses)
        self.prompt_tokens = 0
        self.completion_tokens = 0
        self.attempts = 0
        self.active_model = "fake-deepseek"
        self.seen_messages = []

    def chat_with_tools(self, messages, tools, **_kwargs):
        self.seen_messages.append(json.loads(json.dumps(messages)))
        self.attempts += 1
        self.prompt_tokens += 120
        self.completion_tokens += 60
        return self._responses.pop(0)


class PlaybookAndToolAgentTests(unittest.TestCase):
    def test_playbook_is_design_independent_and_matches_structurally(self):
        forbidden = (
            "barrel_shifter", "fp_rounding", "fixed_point_subtractor", "div_16bit",
            "verified_accu", "LIFObuffer", "verified_adder_64bit", "verified_radix2_div",
            "case1", "case2", "case3", "case4", "case5", "case6", "case7", "case8",
        )
        blob = json.dumps(PLAYBOOK_CARDS)
        for tok in forbidden:
            self.assertNotIn(tok, blob)

        shift_hints = match_playbook_hints(
            {"sequential": False, "has_tainted_xz": False, "top_cell_types": {"$shr": 1}, "opportunities": []},
            "module foo(input [7:0] a, input [2:0] s, output [7:0] y); assign y = a >> s; endmodule",
        )
        self.assertEqual(shift_hints[0]["id"], "logical_rshift_decode")

        sm_hints = match_playbook_hints(
            {
                "sequential": False,
                "has_tainted_xz": False,
                "top_cell_types": {"$add": 1, "$sub": 1, "$lt": 1, "$mux": 2},
                "opportunities": [{"kind": "addsub_branch"}],
            },
            "module bar(input [15:0] a, b, output [15:0] y); assign y = (a[14:0]>b[14:0]) ? a-b : a+b; endmodule",
        )
        self.assertIn("sign_mag_carry_borrow", [h["id"] for h in sm_hints])

        stack_hints = match_playbook_hints(
            {"sequential": True, "has_tainted_xz": True, "top_cell_types": {"$dff": 20}, "opportunities": []},
            "module stk(input clk, output reg [3:0] q); reg [3:0] mem[0:3]; always @(posedge clk) q <= mem[0]; endmodule",
        )
        self.assertIn("shallow_stack_occupancy", [h["id"] for h in stack_hints])
        self.assertIn("AVOID:", format_playbook_for_prompt(sm_hints))

    def test_extract_elab_module_keeps_inline_generate_generic(self):
        wrapped = (
            "module foo #(parameter W = 8)(input [W-1:0] a, output [W-1:0] y);\n"
            "generate if (W == 8) begin : optimized\n"
            "wire [W-1:0] foo__eda_opt_y; assign y = foo__eda_opt_y;\n"
            "end else begin : generic_design\n"
            "foo__generic #(.W(W)) dut(.a(a), .y(y));\n"
            "end endgenerate\nendmodule\n"
            "module foo__generic #(parameter W = 8)(input [W-1:0] a, output [W-1:0] y); assign y = a; endmodule\n"
        )
        self.assertEqual(_extract_elab_module(wrapped, "foo"), wrapped)

    @unittest.skipUnless(shutil.which("yosys"), "requires Yosys")
    def test_tool_agent_dispatches_carry_borrow_plan_and_logs_guard(self):
        src = (
            "module sm_sub #(parameter W = 12)(input [W-1:0] a, input [W-1:0] b, output [W-1:0] y);\n"
            "  wire [W-2:0] ma = a[W-2:0], mb = b[W-2:0];\n"
            "  wire sa = a[W-1], sb = b[W-1], same = sa ~^ sb, gt = mb < ma;\n"
            "  wire [W-2:0] sm = ma + mb, df = ma - mb;\n"
            "  assign y = { same ? (gt ? sa : sb) : ((|sm) & (gt ? sa : sb)), same ? df : sm };\n"
            "endmodule\n"
        )
        responses = [
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {"id": "t1", "type": "function", "function": {"name": "inspect_design", "arguments": "{}"}},
                    {
                        "id": "t2",
                        "type": "function",
                        "function": {
                            "name": "run_carry_borrow_plan",
                            "arguments": json.dumps({
                                "checkpoint_id": "c0",
                                "mode": "carry_borrow",
                                "group": 4,
                                "first": 3,
                                "high": 6,
                                "polarity": 5,
                                "use_x": False,
                                "keep_pass": True,
                                "post_recipe": "none",
                            }),
                        },
                    },
                ],
            },
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {
                        "id": "t3",
                        "type": "function",
                        "function": {
                            "name": "propose_verilog_rewrite",
                            "arguments": json.dumps({
                                "checkpoint_id": "c0",
                                "rationale": "identity check with guard logging",
                                "hypothesis": "verify hypothesis/guard propagation",
                                "guard": "check opposite-sign zero and tie cases",
                                "verilog_code": src,
                            }),
                        },
                    },
                    {
                        "id": "t4",
                        "type": "function",
                        "function": {
                            "name": "finish",
                            "arguments": json.dumps({"best_checkpoint_id": "c1", "summary": "done"}),
                        },
                    },
                ],
            },
        ]
        client = _FakeToolClient(responses)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            rtl = root / "sm_sub.v"
            rtl.write_text(src, encoding="utf-8")
            report, _ = run_tool_agent_case(
                rtl, root / "out", top="sm_sub", max_turns=4, use_mockturtle=False,
                preload_phase1_seeds=False, client=client,
            )
            self.assertIn("sign_mag_carry_borrow", report["playbook_cards"])
            inspect_res = report["actions"][0]["result"]
            self.assertTrue(inspect_res["playbook_card_ids"])
            cb_res = report["actions"][1]["result"]
            self.assertEqual(cb_res["params"]["mode"], "carry_borrow")
            self.assertIn("checkpoint", cb_res)
            rw_res = report["actions"][2]["result"]
            self.assertEqual(rw_res["hypothesis"], "verify hypothesis/guard propagation")
            self.assertEqual(rw_res["guard"], "check opposite-sign zero and tie cases")
            self.assertTrue(rw_res["verified"])
            finish_res = report["actions"][3]["result"]
            self.assertEqual(finish_res["status"], "finished")

    def test_weighted_selection_mode_and_gain_pp(self):
        from src.workflow.state import improves, weighted_gain_pp

        base = {"area": 100.0, "delay_ps": 1000.0, "depth": 10}
        tradeoff = {"area": 103.0, "delay_ps": 500.0, "depth": 6}
        self.assertAlmostEqual(weighted_gain_pp(tradeoff, base), 13.5, places=4)
        self.assertFalse(improves(tradeoff, base, base, selection_mode="strict"))
        self.assertTrue(improves(tradeoff, base, base, selection_mode="weighted"))

    @unittest.skipUnless(shutil.which("yosys"), "requires Yosys")
    def test_sta072_weighted_mode_and_safety_net_beam(self):
        from src.optimizer.llm_client import ModelUnavailable
        from src.tools.sta_evaluator import find_sta_yosys

        try:
            find_sta_yosys()
        except FileNotFoundError:
            self.skipTest("STA_YOSYS (0.72+) not installed")

        src = (
            "module tiny_mux(input [7:0] a, input [2:0] s, output [7:0] y);\n"
            "  assign y = a >> s;\nendmodule\n"
        )

        class _CutOffClient:
            prompt_tokens = 0
            completion_tokens = 0
            attempts = 0
            active_model = "fake-cutoff"

            def chat_with_tools(self, *_args, **_kwargs):
                self.attempts += 1
                raise ModelUnavailable("simulated token cap")

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            rtl = root / "tiny_mux.v"
            rtl.write_text(src, encoding="utf-8")
            report, _ = run_tool_agent_case(
                rtl,
                root / "out",
                top="tiny_mux",
                max_turns=2,
                use_mockturtle=False,
                preload_phase1_seeds=False,
                evaluator="sta072",
                selection_mode="weighted",
                client=_CutOffClient(),
            )
            self.assertEqual(report["evaluator"], "sta072")
            self.assertEqual(report["selection_mode"], "weighted")
            self.assertIn("weighted_gain_pp", report)
            self.assertIn("both_smaller", report)
            self.assertTrue(any(a["tool"] == "safety_net_pareto_beam" for a in report["actions"]))

    @unittest.skipUnless(shutil.which("yosys"), "requires Yosys")
    def test_tool_agent_dispatches_phase40_plans(self):
        from tests.unit.test_accum_and_stack import _make_accum, _make_stack
        from tests.unit.test_pipe_adder import _make_pipe_adder

        cases = [
            (
                "padd",
                _make_pipe_adder(3, 8, parametric=False),
                "run_pipe_adder_plan",
                {"checkpoint_id": "c0", "sub_chunks": 2, "fixup": "xor", "free_shift": True, "skip_group": 3},
                "pa_fs_sc2sg3sa-1mc0_bl_xor_pp1",
            ),
            (
                "acc_test",
                _make_accum(w_in=8),
                "run_accum_plan",
                {"checkpoint_id": "c0", "ungated_p": True, "skip_group": 3, "neg_g_mask": 33, "half_sum_xor": True},
                "acc_u1sg3m21h1",
            ),
            (
                "lifo_test",
                _make_stack(w=4, depth=4),
                "run_stack_plan",
                {"checkpoint_id": "c0", "inv_mask": 11, "drop_pop_clear": True},
                "stk_invb_d1",
            ),
        ]
        for top, src, tool_name, args, expect_substr in cases:
            with self.subTest(tool=tool_name):
                responses = [
                    {
                        "role": "assistant",
                        "content": "",
                        "tool_calls": [
                            {
                                "id": "t1",
                                "type": "function",
                                "function": {"name": tool_name, "arguments": json.dumps(args)},
                            },
                            {
                                "id": "t2",
                                "type": "function",
                                "function": {"name": "finish", "arguments": json.dumps({"best_checkpoint_id": "c1", "summary": "ok"})},
                            },
                        ],
                    }
                ]
                with tempfile.TemporaryDirectory() as tmp:
                    root = Path(tmp)
                    rtl = root / f"{top}.v"
                    rtl.write_text(src, encoding="utf-8")
                    report, _ = run_tool_agent_case(
                        rtl,
                        root / "out",
                        top=top,
                        max_turns=2,
                        use_mockturtle=False,
                        preload_phase1_seeds=False,
                        client=_FakeToolClient(responses),
                    )
                    res = report["actions"][0]["result"]
                    self.assertNotIn("error", res, res)
                    self.assertIn(expect_substr, res["checkpoint"]["label"])
                    if tool_name == "run_stack_plan":
                        self.assertTrue(res["verified"], res.get("verify_msg"))

    def test_dynamic_tool_filtering_and_compact_schema_size(self):
        from src.optimizer.playbook import match_playbook_hints
        from src.optimizer.tool_agent import TOOL_SCHEMAS, _build_system_prompt, _select_tool_schemas

        generic_src = "module alu(input [7:0] a, b, input sel, output [7:0] y); assign y = sel ? (a + b) : (a & b); endmodule\n"
        hints = match_playbook_hints({"sequential": False, "has_tainted_xz": False, "top_cell_types": {"$add": 1, "$and": 1, "$mux": 1}, "opportunities": []}, generic_src)
        active = _select_tool_schemas(generic_src, "alu", hints)
        names = {s["function"]["name"] for s in active}
        self.assertIn("propose_verilog_rewrite", names)
        self.assertIn("propose_egglog_rule", names)
        self.assertIn("run_pareto_beam", names)
        for specialized in ("run_stack_plan", "run_pipe_adder_plan", "run_radix_div_plan", "run_round_plan", "run_comb_div_plan", "run_accum_plan", "run_carry_borrow_plan"):
            self.assertNotIn(specialized, names)
        self.assertLess(len(json.dumps(active)), len(json.dumps(TOOL_SCHEMAS)) * 0.45)
        self.assertLess(len(_build_system_prompt("abc", "strict", names)), 2200)

    @unittest.skipUnless(shutil.which("yosys"), "requires Yosys")
    def test_agent_experience_retrieval_and_online_recording(self):
        from src.optimizer.experience import ExperienceStore, Skill
        from src.optimizer.experience_seed import build_seed_store

        seed_arch = Path("output/phase42_unseen_rtl")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            db = root / "exp.sqlite3"
            store = ExperienceStore(db)
            store.record(
                Skill(("mux", "multiply"), "Factor shared shift-add base before final mux.", "No overflow on unsigned bus."),
                "other_design_hash", "module o(input [7:0] a, input s, output [7:0] y); assign y = s ? (a + 8'd1) : a; endmodule",
                "module o(input [7:0] a, input s, output [7:0] y); assign y = a + s; endmodule",
                {"area": 100.0, "depth": 8}, {"area": 80.0, "depth": 6}, "unit_seed",
                source="pre_l10_playbook", design_family="other_fam", allow_seed=True,
            )
            store.record_anti_pattern(
                ("mux", "multiply"), "Do not fold explicit 1'bx outputs to 0.", "Check 4-state X.",
                "other_design_hash2", "FOUR_STATE_X", "unit_seed",
                sequential=False, source="pre_l10_playbook", design_family="other_fam2",
            )
            src = "module my_mul(input [11:0] a, input s, output [15:0] y); assign y = s ? (a * 16'd13) : (a * 16'd5); endmodule\n"
            opt = "module my_mul(input [11:0] a, input s, output [15:0] y); wire [15:0] base = (a << 2) + a; assign y = base + (s ? (a << 3) : 16'd0); endmodule\n"
            responses = [
                {
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [
                        {
                            "id": "t1",
                            "type": "function",
                            "function": {
                                "name": "propose_verilog_rewrite",
                                "arguments": json.dumps({
                                    "checkpoint_id": "c0",
                                    "rationale": "Factor 13=5+8 into shared shift-add base.",
                                    "hypothesis": "Single shared base plus masked shift removes two constant multipliers.",
                                    "guard": "Unsigned 12-bit; exact mod 2^16.",
                                    "verilog_code": opt,
                                }),
                            },
                        },
                        {
                            "id": "t2",
                            "type": "function",
                            "function": {"name": "finish", "arguments": json.dumps({"best_checkpoint_id": "c1", "summary": "ok"})},
                        },
                    ],
                }
            ]
            client = _FakeToolClient(responses)
            rtl = root / "my_mul.v"
            rtl.write_text(src, encoding="utf-8")
            report, _ = run_tool_agent_case(
                rtl, root / "out", top="my_mul", max_turns=2, use_mockturtle=False,
                preload_phase1_seeds=False, experience_path=db, client=client,
            )
            self.assertTrue(report["experience_loaded"])
            self.assertIsNone(report["experience_error"])
            user_msg = client.seen_messages[0][1]["content"]
            self.assertIn("PRIOR VERIFIED EXPERIENCE:", user_msg)
            self.assertIn("Factor shared shift-add base", user_msg)
            self.assertIn("AVOID [FOUR_STATE_X]", user_msg)
            # Verify agent_online rewrite was persisted back into SQLite for future designs.
            new_bundle = store.retrieve_bundle("different_fp", src, design_family="other_new_fam", max_skills=5)
            self.assertTrue(
                any("masked shift" in v["strategy"] for v in new_bundle["skills"].values()),
                new_bundle,
            )
            if seed_arch.is_dir():
                mined, st = build_seed_store([seed_arch], root / "mined.sqlite3", exclude_families=["unseen_mux_mul"])
                self.assertGreaterEqual(st["llm_skills"], 1)
                self.assertEqual(st["skipped_excluded"], 1)
                self.assertTrue(mined.summary())


