"""Regression checks for G3 structural candidates and secondary ranking."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from src.optimizer.beam_search import _pick_cross_flow
from src.optimizer.fsm_min import minimize_fsm_states, recode_table
from src.optimizer.structural_rules import factor_sum_pairs, fold_and_precompute, fold_cyclic_banks
from src.tools.formal_checker import FormalChecker
from src.utils.verilog_helper import uncomment


def controller():
    return """module dut(input clk, reset, en, output reg flag);
    localparam WAIT0=3'd0, WAIT1=3'd4, GO=3'd7;
    reg [2:0] state;
    reg [2:0] next;
    always @(posedge clk) begin
        if (reset) state <= WAIT0; else state <= next;
    end
    always @* begin
        case (state)
            WAIT0: begin next = en ? GO : WAIT1; flag = 0; end
            WAIT1: begin next = en ? GO : WAIT0; flag = 0; end
            GO: begin next = en ? GO : WAIT0; flag = 1; end
            default: begin next = WAIT0; flag = 0; end
        endcase
    end
endmodule"""


def ring(count=3, width=5, depth=4, *, busy=True):
    decl = []
    blocks = []
    for i in range(count):
        bank = f"buf_{i}"
        decl.append(f"reg [{width-1}:0] {bank}[{depth-1}:0];")
        loop = f"for (k=0; k<{depth}; k=k+1) begin"
        blocks.append(f"""
        {3*i}: begin if (en) begin {loop} {bank}[k] <= sample; end
            phase <= {3*i+1}; end end
        {3*i+1}: begin {loop} {bank}[k] <= {bank}[k] ^ 3; end
            phase <= {3*i+2}; end
        {3*i+2}: begin {loop} q <= {bank}[k]; end
            phase <= {(3*i+3)%(3*count)}; end""")
    code = f"""module dut(input clk, rst, en, input [{width-1}:0] sample,
                        output reg [{width-1}:0] q);
    {' '.join(decl)}
    reg [{(3*count-1).bit_length()-1}:0] phase;
    integer k;
    always @(posedge clk) begin
        if (rst) begin phase <= 0; q <= 0; end
        else begin case(phase) {''.join(blocks)} endcase end
    end
endmodule"""
    if busy:
        # The transaction status is observable, even with arbitrarily long stalls.
        code = code.replace(" q);", " q, output reg active);")
        code = code.replace("q <= 0;", "q <= 0; active <= 0;")
        code = code.replace("if (en) begin", "if (en) begin active <= 1;")
        code = code.replace("q <= buf_", "active <= 0; q <= buf_")
    return code


class G3Tests(unittest.TestCase):
    def prove(self, original, candidate):
        self.assertNotEqual(uncomment(original), candidate)
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            a, b = root / "original.v", root / "candidate.v"
            a.write_text(original)
            b.write_text(candidate)
            ok, msg = FormalChecker().verify(a, b, "dut", root / "proof")
            self.assertTrue(ok, msg)

    def test_moore_syntax(self):
        for sensitivity in ("always @*", "always @(*)", "always_comb"):
            rtl = controller().replace("always @*", sensitivity)
            self.prove(rtl, minimize_fsm_states(rtl, "dut"))

    def test_conditional_default_untouched(self):
        rtl = controller().replace("default: begin next", "default: begin if (en) next")
        self.assertEqual(minimize_fsm_states(rtl, "dut"), uncomment(rtl))

    def test_private_state_encoding(self):
        rtl = controller().replace("reg [2:0] state;\n    reg [2:0] next;", "reg [2:0] next, state;")
        self.prove(rtl, recode_table(rtl, "dut", gray=True))
        visible = rtl.replace("endmodule", "wire probe = state[2]; endmodule")
        for rule in (minimize_fsm_states, recode_table):
            self.assertEqual(rule(visible, "dut"), uncomment(visible))

    def test_partial_sums(self):
        rtl = """module dut(input [5:0] x,y,z,w, input [1:0] op, output reg [7:0] q);
        always @* case (op)
            0: q=x+y+z+w;
            1: q=w+x;
            2: q=y+z;
            default: q=z+w+x+y;
        endcase endmodule"""
        new = factor_sum_pairs(rtl, "dut")
        self.assertEqual(new.count("(w + x) + (y + z)"), 2)
        self.prove(rtl, new)
        signed = rtl.replace("input [5", "input signed [5")
        self.assertEqual(factor_sum_pairs(signed, "dut"), uncomment(signed))

    def test_repeated_phases(self):
        for count, width, depth in [(2, 4, 3), (3, 5, 4)]:
            rtl = ring(count, width, depth)
            for rule in (fold_cyclic_banks, fold_and_precompute):
                self.prove(rtl, rule(rtl, "dut"))

    def test_hidden_phase_requires_proof(self):
        # Without an externally visible status, induction may not converge.
        # The workflow must never ship a speculative result in that case.
        from src.workflow.runner import run_case

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "private.v"
            source.write_text(ring(2, 4, 3, busy=False))
            result, directory = run_case(source, root / "out", top="dut", backend="local", rounds=1)
            attempt = result["rounds"][0]
            self.assertEqual(attempt["source"], "fold-and-precompute")
            if not attempt["verified"]:
                self.assertEqual((directory / "optimized.v").read_bytes(), source.read_bytes())
                self.assertEqual(result["selection"], "baseline_fallback")
            else:
                self.assertIn("proved", result["final_checks"]["formal"])

    def test_nonuniform_bank_or_extra_reader(self):
        for rtl in [
            ring().replace("^ 3", "^ 2", 1),
            ring().replace("k<4", "k<3", 1),
            ring().replace("endmodule", "wire probe = buf_0[0][0]; endmodule"),
        ]:
            self.assertEqual(fold_cyclic_banks(rtl, "dut"), uncomment(rtl))

    def test_cross_flow_preserves_source_and_survives_failure(self):
        base = dict(area=100, delay_ps=200, depth=7)
        work = Path("run/beam_polish/_cross_flow")
        options = [dict(path=Path(f"run/opt{i}.v"), metrics=dict(base, area=50 + i)) for i in range(4)]
        options[-1]["seed"] = "source"

        def evaluate(path, _):
            if path is None:
                return base
            if path == options[0]["path"]:
                raise RuntimeError("timing unavailable")
            return dict(base, area=80, delay_ps=190 if path == options[-1]["path"] else 210)

        log = {}
        self.assertEqual(_pick_cross_flow(options, base, evaluate, work, 3, log), options[-1])
        self.assertTrue(log["joint"])
        self.assertEqual(len(log["checked"]), 3)
        self.assertIn("error", log["checked"][0])
        self.assertEqual(_pick_cross_flow(options, base, lambda *_: None, work, 3, {}), options[0])

    def test_inconclusive_induction_only_stops_with_verified_seed(self):
        from unittest.mock import patch
        from src.optimizer import beam_search as beam
        from src.utils.verilog_helper import interface

        baseline = dict(area=100, depth=4, delay_ps=100)
        rtl = "module dut(input a, output y); assign y=a; endmodule"

        def candidate(_, __, top, op, work):
            return rtl.replace("assign", f"wire dummy_{op.replace('-', '_')}; assign")

        with TemporaryDirectory() as tmp, patch.object(beam, "generate_rtlil_candidate", candidate):
            root = Path(tmp)
            seed = dict(path=root / "source.v", seed="rtl", metrics=dict(baseline, area=90))
            for prior in ([seed], []):
                winner, checks = beam.run_pareto_beam(
                    [{"label": "base", "elab": rtl}],
                    rtl,
                    "dut",
                    interface(rtl, "dut"),
                    baseline,
                    baseline,
                    root,
                    workers=1,
                    use_mockturtle=False,
                    max_verify=4,
                    measure_fn=lambda *_: (dict(baseline, area=80), None),
                    sec_fn=lambda *_: (False, "Induction did not converge within bound"),
                    secondary_eval_fn=lambda p, _: baseline if p is None else seed["metrics"],
                    verified_seeds=prior,
                )
                self.assertEqual(winner, seed if prior else None)
                self.assertEqual(len(checks), 3 if prior else 4)
                self.assertEqual("stop_reason" in checks[-1], bool(prior))
