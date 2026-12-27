"""Regression tests for the STA model, averaging convention and published evidence."""

from hashlib import sha256
import json
from pathlib import Path
import re
from statistics import mean
from tempfile import TemporaryDirectory
import unittest

from mapsta import BIN, HERE, LIB, GOLD, timinglib, invoke
from shortlist import gains
from choose import combos


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


class TimingTests(unittest.TestCase):
    def test_sequential_path(self):
        # 111 ps CK to Q, 44 ps inverter and 40 ps setup on the capturing flop.
        with TemporaryDirectory() as tmp:
            p = Path(tmp) / "timing.v"
            p.write_text(
                timinglib("33")
                + """
module top(input a, input c, output y);
    wire d,q;
    DFF_X1 first(.CK(c),.D(a),.Q(q));
    INV_X1 comb(.A(q),.ZN(d));
    DFF_X1 last(.CK(c),.D(d),.Q(y));
endmodule
"""
            )
            log = invoke(BIN, "read_verilog -specify timing.v; hierarchy -top top; sta top", tmp)
            self.assertEqual(re.findall(r"Latest arrival time in .*? is (\d+)", log), ["195"])

    def test_aggregate_flows_before_division(self):
        self.assertEqual(gains([[1, 6, 5], [5, 4, 7]], [[2, 8, 10], [8, 12, 5]]), [40, 50, 20])


class EvidenceTests(unittest.TestCase):
    def load(self, name):
        report = json.loads((HERE / f"results/{name}.json").read_text())
        self.assertEqual(report["liberty_sha256"], digest(LIB))
        self.assertEqual([r["case"] for r in report["rows"]], list(range(1, 9)))
        for r in report["rows"]:
            self.assertEqual(r["original"]["sha256"], digest(GOLD / f"case{r['case']}/rtl.v"))
        return report

    def check_proof(self, proof, i):
        self.assertTrue(proof["formal"])
        self.assertTrue(proof["stress"])
        self.assertTrue(proof["outputs"])
        self.assertEqual(set(proof["vcd_seeds_passed"]), {"0xdeadbeef", "0x12345678"})
        if i in (2, 3, 7):
            self.assertIn("PASS", proof["override"])

    def test_native_results(self):
        report = self.load("native_sta")
        for model, h in report["specify_sha256"].items():
            self.assertEqual(h, sha256(timinglib(model).encode()).hexdigest())
        for profile in ("dense", "floor", "focus", "joint"):
            results = []
            for row in report["rows"]:
                i = row["case"]
                opt = row[profile]
                self.assertEqual(opt["sha256"], digest(HERE / f"sta/{profile}/case{i}.v"))
                self.check_proof(opt["proof"], i)
                base = row["original"]["flows"]
                self.assertEqual(len(opt["flows"]), 2)
                for flow, orig in zip(opt["flows"], base, strict=True):
                    self.assertEqual(len(flow), 3)
                    self.assertTrue(all(0 < a < b for a, b in zip(flow, orig, strict=True)))
                results.append(gains(opt["flows"], base))
                self.assertEqual(opt["gain"], results[-1])
            self.assertEqual(
                report["mean_gain_pct"][profile], [round(mean(c), 5) for c in zip(*results)]
            )

    def test_shortlist_frontier(self):
        front = combos(strict=True, folder=None)
        report = self.load("native_sta")
        for name, minimum in (("dense", 0), ("focus", 15), ("joint", 20), ("floor", None)):
            chosen = (
                next(c for c in reversed(front) if c["a"] >= 18.55)
                if minimum is None
                else next(c for c in front if c["t"] >= minimum)
            )
            for key, gain in zip(("a", "t", "pin"), report["mean_gain_pct"][name]):
                self.assertAlmostEqual(chosen[key], gain, places=4, msg=name)
            for record, row in zip(chosen["picks"], report["rows"], strict=True):
                self.assertEqual(record["metrics"], row[name]["flows"])

    def test_crosscheck_hashes(self):
        for name, other in (("dense", "floor"), ("focus", "joint")):
            for r in self.load(f"abc_check_{name}")["rows"]:
                for k, profile in [("candidate", name), ("reference", other)]:
                    self.assertEqual(r[k]["sha256"], digest(HERE / f"sta/{profile}/case{r['case']}.v"))
        for r in self.load("sta_comparison")["rows"]:
            for profile in ("cases", "primary", "area", "abc_area", "abc_joint"):
                root = HERE / "sta" if profile.startswith("abc") else HERE
                self.assertEqual(r[profile]["sha256"], digest(root / f"{profile}/case{r['case']}.v"))

    def test_abc_results(self):
        for profile in ("abc_area", "abc_joint"):
            report = self.load(profile)
            for row in report["rows"]:
                i = row["case"]
                self.assertEqual(row["candidate"]["sha256"], digest(HERE / f"sta/{profile}/case{i}.v"))
                self.check_proof(row["verification"], i)
                self.assertTrue(row["accepted"])
            for k in ("area", "delay_ps"):
                gains_pct = [
                    100 * (1 - r["candidate"]["synth"][k] / r["original"]["synth"][k])
                    for r in report["rows"]
                ]
                self.assertAlmostEqual(mean(gains_pct), report["summary"]["gain"]["synth"][k], places=5)


if __name__ == "__main__":
    unittest.main()
