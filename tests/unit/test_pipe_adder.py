"""Unit tests for the general parameterized chunked pipelined-adder optimizer."""

from pathlib import Path
import shutil
import tempfile
import unittest

from src.optimizer.pipe_adder import generate_pipe_adder_candidate
from src.tools.formal_checker import FormalChecker
from src.utils.verilog_helper import interface


def _make_pipe_adder(stages: int, stg_w: int, *, parametric: bool = False) -> str:
    total_w = stages * stg_w
    hdr = (
        f"module padd #(parameter DATA_WIDTH = {total_w}, parameter STG_WIDTH = {stg_w})"
        if parametric
        else "module padd"
    )
    decls = [
        f"{hdr}(",
        "    input clk, input rst_n, input i_en,",
        "    input [DATA_WIDTH-1:0] adda, input [DATA_WIDTH-1:0] addb," if parametric else f"    input [{total_w-1}:0] adda, input [{total_w-1}:0] addb,",
        "    output [DATA_WIDTH:0] result, output reg o_en" if parametric else f"    output [{total_w}:0] result, output reg o_en",
        ");",
    ]
    w_expr = "STG_WIDTH" if parametric else str(stg_w)
    for j in range(1, stages):
        decls.append(f"reg stage{j};")
    for j in range(stages):
        decls.append(f"wire [{w_expr}-1:0] a{j+1}; wire [{w_expr}-1:0] b{j+1};")
        decls.append(f"reg c{j+1}; reg [{w_expr}-1:0] s{j+1};")
        for t in range(1, j + 1):
            decls.append(f"reg [{w_expr}-1:0] a{j+1}_ff{t}; reg [{w_expr}-1:0] b{j+1}_ff{t};")
        for t in range(1, stages - j):
            decls.append(f"reg [{w_expr}-1:0] s{j+1}_ff{t};")
    for j in range(stages):
        lo = j * stg_w
        hi = (j + 1) * stg_w - 1
        decls.append(f"assign a{j+1} = adda[{hi}:{lo}];")
        decls.append(f"assign b{j+1} = addb[{hi}:{lo}];")

    # Enable shift register
    rst_en = " ".join([f"stage{j} <= 1'b0;" for j in range(1, stages)] + ["o_en <= 1'b0;"])
    upd_en = ["stage1 <= i_en;"] + [f"stage{j} <= stage{j-1};" for j in range(2, stages)] + [f"o_en <= stage{stages-1};"]
    decls.append(f"always @(posedge clk, negedge rst_n) begin if (!rst_n) begin {rst_en} end else begin {' '.join(upd_en)} end end")

    # Operand delay lines
    rst_ab, upd_ab = [], []
    for j in range(1, stages):
        for t in range(1, j + 1):
            rst_ab.append(f"a{j+1}_ff{t} <= 'd0; b{j+1}_ff{t} <= 'd0;")
            sa = f"a{j+1}" if t == 1 else f"a{j+1}_ff{t-1}"
            sb = f"b{j+1}" if t == 1 else f"b{j+1}_ff{t-1}"
            upd_ab.append(f"a{j+1}_ff{t} <= {sa}; b{j+1}_ff{t} <= {sb};")
    decls.append(f"always @(posedge clk, negedge rst_n) begin if (!rst_n) begin {' '.join(rst_ab)} end else begin {' '.join(upd_ab)} end end")

    # Sum delay lines
    rst_s, upd_s = [], []
    for j in range(stages - 1):
        for t in range(1, stages - j):
            rst_s.append(f"s{j+1}_ff{t} <= 'd0;")
            ss = f"s{j+1}" if t == 1 else f"s{j+1}_ff{t-1}"
            upd_s.append(f"s{j+1}_ff{t} <= {ss};")
    decls.append(f"always @(posedge clk, negedge rst_n) begin if (!rst_n) begin {' '.join(rst_s)} end else begin {' '.join(upd_s)} end end")

    # Stage adders
    for j in range(stages):
        en = "i_en" if j == 0 else f"stage{j}"
        aa = "a1" if j == 0 else f"a{j+1}_ff{j}"
        bb = "b1" if j == 0 else f"b{j+1}_ff{j}"
        rhs = f"{aa} + {bb}" if j == 0 else f"{aa} + {bb} + c{j}"
        decls.append(
            f"always @(posedge clk, negedge rst_n) begin if (!rst_n) begin c{j+1} <= 1'b0; s{j+1} <= 'd0; end "
            f"else if ({en}) begin {{c{j+1}, s{j+1}}} <= {rhs}; end else begin c{j+1} <= c{j+1}; s{j+1} <= s{j+1}; end end"
        )
    parts = [f"c{stages}", f"s{stages}"] + [f"s{j+1}_ff{stages-1-j}" for j in range(stages - 2, -1, -1)]
    decls.append(f"assign result = {{{', '.join(parts)}}};")
    decls.append("endmodule\n")
    return "\n".join(decls)


@unittest.skipUnless(shutil.which("yosys"), "requires Yosys")
class PipeAdderTests(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root = Path(t.name)

    def _prove(self, gold_src, opt_src, tag):
        g = self.root / f"{tag}_g.v"
        c = self.root / f"{tag}_c.v"
        g.write_text(gold_src)
        c.write_text(opt_src)
        ok, msg = FormalChecker(timeout=45).verify(g, c, "padd", self.root / f"{tag}_fc")
        self.assertTrue(ok, msg)

    def test_synthetic_3stage_and_deferred_chunks(self):
        src = _make_pipe_adder(3, 8, parametric=False)
        for sc, fx, defer in [(1, "xor", False), (2, "xor", True), (2, "add", True), (4, "xor", True)]:
            with self.subTest(sc=sc, fx=fx, defer=defer):
                cand = generate_pipe_adder_candidate(src, "padd", sub_chunks=sc, fixup=fx, defer_stage0=defer)
                self.assertEqual(interface(src, "padd").signature(), interface(cand, "padd").signature())
                self._prove(src, cand, f"s3_{sc}_{fx}_{int(defer)}")

    def test_parameter_override_preserves_original_logic(self):
        src = _make_pipe_adder(4, 8, parametric=True)
        cand = generate_pipe_adder_candidate(src, "padd", sub_chunks=2, fixup="xor", pipe_prop=True, defer_stage0=True)
        self.assertIn("__eda_gold", cand)
        self._prove(src, cand, "p4_def")
        self._prove(
            src.replace("DATA_WIDTH = 32", "DATA_WIDTH = 16").replace("STG_WIDTH = 8", "STG_WIDTH = 4"),
            cand.replace("DATA_WIDTH = 32", "DATA_WIDTH = 16").replace("STG_WIDTH = 8", "STG_WIDTH = 4"),
            "p4_ovr",
        )

    def test_free_shift_and_parameter_override(self):
        src3 = _make_pipe_adder(3, 8, parametric=False)
        for sg, fx, pp in [(0, "xor", True), (3, "xor", False), (3, "add", True)]:
            with self.subTest(sg=sg, fx=fx, pp=pp):
                cand = generate_pipe_adder_candidate(
                    src3, "padd", sub_chunks=2, fixup=fx, pipe_prop=pp, free_shift=True, skip_group=sg
                )
                self.assertEqual(interface(src3, "padd").signature(), interface(cand, "padd").signature())
                self._prove(src3, cand, f"fs3_{sg}_{fx}_{int(pp)}")

        src4 = _make_pipe_adder(4, 8, parametric=True)
        cand4 = generate_pipe_adder_candidate(
            src4, "padd", sub_chunks=2, fixup="xor", pipe_prop=True, free_shift=True, skip_group=3
        )
        self.assertIn("__eda_gold", cand4)
        if shutil.which("iverilog"):
            import subprocess
            c4_path = self.root / "fs4_iverilog.v"
            c4_path.write_text(cand4, encoding="utf-8")
            proc = subprocess.run(["iverilog", "-g2012", "-o", str(self.root / "fs4.vvp"), str(c4_path)], capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, proc.stderr)
        self._prove(src4, cand4, "fs4_def")
        self._prove(
            src4.replace("DATA_WIDTH = 32", "DATA_WIDTH = 16").replace("STG_WIDTH = 8", "STG_WIDTH = 4"),
            cand4.replace("DATA_WIDTH = 32", "DATA_WIDTH = 16").replace("STG_WIDTH = 8", "STG_WIDTH = 4"),
            "fs4_ovr",
        )

    def test_rejects_bad_params_and_non_divisible(self):
        src = _make_pipe_adder(2, 6, parametric=False)
        with self.assertRaises(ValueError):
            generate_pipe_adder_candidate(src, "padd", sub_chunks=4)
        with self.assertRaises(ValueError):
            generate_pipe_adder_candidate(src, "padd", sub_chunks=3)
        with self.assertRaises(ValueError):
            generate_pipe_adder_candidate("module padd(input a, output y); assign y = a; endmodule", "padd")
