"""Reproduce the L3 selection from the archive and bind its proof to the emitted RTL."""

from hashlib import sha256
from statistics import mean
import json
import unittest
from itertools import product
from unittest.mock import patch
from final3 import ARCHIVE, REFERENCE, REPORT, STA, render, rtl, select
from robust import solve


def per_flow(report, name):
    return [
        [
            100
            * mean(1 - r[name]["flows"][f][k] / r["original"]["flows"][f][k] for r in report["rows"])
            for k in range(3)
        ]
        for f in range(2)
    ]


class ThirdSweepTest(unittest.TestCase):
    def test_archived_parameters(self):
        for row in map(json.loads, ARCHIVE.read_text().splitlines()):
            render(row)

    def test_receipts(self):
        current = json.loads(REPORT.read_text())
        for key in (
            "liberty_sha256",
            "specify_sha256",
            "mapper",
            "verifier",
            "flow_order",
            "baseline_mape_pct",
        ):
            self.assertEqual(REFERENCE[key], current[key])
        for name, s in select().items():
            for k, v in zip(("a", "t", "pin"), current["mean_gain_pct"][name], strict=True):
                self.assertAlmostEqual(s[k], v, places=4)
            for row, ref, pick in zip(current["rows"], REFERENCE["rows"], s["p"], strict=True):
                self.assertEqual(row["original"], ref["original"])
                i = row["case"]
                d = row[name]
                path = STA / name / f"case{i}.v"
                self.assertEqual(rtl(i, pick), path.read_text())
                self.assertEqual(d["sha256"], sha256(path.read_bytes()).hexdigest())
                self.assertEqual(d["flows"], pick["metrics"])
                self.assertTrue(d["both_smaller"])
                self.assertTrue(d["proof"]["formal"] and d["proof"]["stress"])
                self.assertEqual(len(set(d["proof"]["vcd_seeds_passed"])), 2)
                if i in (2, 3, 7):
                    self.assertIn("PASS", d["proof"]["override"])
        for a, _, _ in per_flow(current, "l3_area"):
            self.assertGreater(a, 18.5)
        for _, t, pin in per_flow(current, "l3_joint"):
            self.assertGreater(min(t, pin), 20)
        other = json.loads((STA.parent / "results/l3_abc.json").read_text())
        for row, check in zip(current["rows"], other["rows"], strict=True):
            self.assertEqual(row["l3_area"]["sha256"], check["candidate"]["sha256"])
            self.assertEqual(row["l3_joint"]["sha256"], check["reference"]["sha256"])

    def test_branch_bound(self):
        # Compare to brute force on eight small two-choice problems.
        base = {"rows": [dict(original=dict(flows=[[100, 100, 100]] * 2)) for _ in range(8)]}
        choices = []
        for i in range(8):
            choices.append(
                [
                    dict(case=i + 1, metrics=[[70, 89 + i, 87], [75, 85, 83]]),
                    dict(case=i + 1, metrics=[[89, 68, 66], [90 + i, 75, 73]]),
                ]
            )
        pool = [r for pair in choices for r in pair]

        def gains(rows):
            return [[100 - mean(r["metrics"][f][k] for r in rows) for k in range(3)] for f in range(2)]

        with patch("robust.natives", return_value=[]), patch("robust.REFERENCE", base):
            for goal, key in [("area", 0), ("delay", 1)]:
                result = solve(pool, goal, 14, 16)
                feasible = []
                for rows in product(*choices):
                    v = gains(rows)
                    if (
                        min(b for x in v for b in (x[1:] if key else x[:1])) >= 14
                        and mean(x[key] for x in v) >= 16
                    ):
                        feasible.append(mean(x[1 - key] for x in v))
                self.assertEqual(max(feasible), result["a" if key else "t"])
            with self.assertRaises(ValueError):
                solve(pool, "area", 45, 45)


if __name__ == "__main__":
    unittest.main()
