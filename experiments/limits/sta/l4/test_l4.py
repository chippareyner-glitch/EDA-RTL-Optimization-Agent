"""Check measured, selected, written and proven designs against the frozen controls."""

import importlib
from hashlib import sha256
from itertools import combinations
import json
from statistics import mean
import unittest

from final4 import ARCHIVE, FAMILIES, REFERENCE, REPORT, STA, read, render, rtl, select
from alignment4 import pairs
from shortlist import gains


def by_flow(report, name):
    return [
        [
            100
            * mean(
                1 - row[name]["flows"][f][m] / row["original"]["flows"][f][m] for row in report["rows"]
            )
            for m in range(3)
        ]
        for f in range(2)
    ]


class FourthSweepTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = json.loads(REPORT.read_text())

    def test_sweep_integrity(self):
        archived = {f: {} for f in FAMILIES}
        for row in read(ARCHIVE):
            render(row)
            family = archived[row["family"]]
            self.assertNotIn(row["hash"], family)
            family[row["hash"]] = row["case"]
        for name, group in archived.items():
            module = importlib.import_module(name)
            expect = {sha256(s.encode()).hexdigest(): module.CASE for _, s in module.generate()}
            self.assertEqual(group, expect, name)

    def test_results_match_exact_designs(self):
        data = self.report
        for k in (
            "liberty_sha256",
            "specify_sha256",
            "mapper",
            "verifier",
            "flow_order",
            "baseline_mape_pct",
            "metrics",
        ):
            self.assertEqual(data[k], REFERENCE[k])
        picks = select()
        self.assertEqual(set(picks), set(data["mean_gain_pct"]))
        for name, q in picks.items():
            for row, ref, r in zip(data["rows"], REFERENCE["rows"], q["p"], strict=True):
                self.assertEqual(row["original"], ref["original"])
                i = row["case"]
                measured = row[name]
                path = STA / name / f"case{i}.v"
                self.assertEqual(path.read_text(), rtl(i, r))
                self.assertEqual(sha256(path.read_bytes()).hexdigest(), measured["sha256"])
                self.assertEqual(r["metrics"], measured["flows"], (i, name))
                baseline = row["original"]["flows"]
                self.assertEqual(gains(measured["flows"], baseline), measured["gain"])
                self.assertTrue(measured["both_smaller"])
                for x, y in zip(measured["flows"], baseline, strict=True):
                    self.assertTrue(all(a < b for a, b in zip(x, y, strict=True)))
                evidence = measured["proof"]
                self.assertTrue(evidence["formal"] and evidence["stress"])
                self.assertEqual(len(set(evidence["vcd_seeds_passed"])), 2)
                if i in (2, 3, 7):
                    self.assertIn("PASS", evidence["override"])
            for k, m in enumerate(("a", "t", "pin")):
                self.assertAlmostEqual(q[m], data["mean_gain_pct"][name][k], places=4)

    def test_portfolio_targets(self):
        g = self.report["mean_gain_pct"]
        self.assertGreater(g["l4_area"][0], 18.55)
        self.assertGreater(g["l4_area"][1], 20)
        self.assertGreater(g["l4_fast"][0], 17)
        self.assertGreater(g["l4_fast"][1], 25)
        for name, target in [("l4_compact", 19), ("l4_area", 18.5)]:
            self.assertGreater(min(v[0] for v in by_flow(self.report, name)), target)
        self.assertGreater(min(min(v[1:]) for v in by_flow(self.report, "l4_joint")), 20)

    def test_alignment(self):
        report = json.loads((REPORT.parent / "l4_alignment.json").read_text())
        self.assertEqual(report["source_report_sha256"], sha256(REPORT.read_bytes()).hexdigest())
        data = report["measurements"]
        self.assertEqual(set(data), set(report["recipes"]))
        self.assertEqual(len(report["summary"]), len(list(combinations(data, 2))))
        self.assertEqual(json.loads(json.dumps(list(pairs(data)))), report["summary"])
        main = report["summary"][0]
        self.assertEqual(main["pair"], self.report["flow_order"])
        self.assertEqual(main["baseline_mape_pct"], self.report["baseline_mape_pct"])
        self.assertEqual(main["gain_pct"], self.report["mean_gain_pct"]["l4_area"])
        for f, name in enumerate(self.report["flow_order"]):
            for calc, row in zip(data[name], self.report["rows"], strict=True):
                for k in ("original", "l4_area"):
                    self.assertEqual(calc[k], row[k]["flows"][f])

    def test_abc_identity(self):
        abc = json.loads((REPORT.parent / "l4_abc.json").read_text())
        self.assertEqual(abc["liberty_sha256"], self.report["liberty_sha256"])
        for a, r in zip(abc["rows"], self.report["rows"], strict=True):
            for label, key in [
                ("original", "original"),
                ("candidate", "l4_area"),
                ("reference", "l4_joint"),
            ]:
                self.assertEqual(a[label]["sha256"], r[key]["sha256"])


if __name__ == "__main__":
    unittest.main()
