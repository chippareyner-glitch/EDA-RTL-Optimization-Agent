"""Reproduce the score from unrounded two-flow measurements and the delivered designs."""

import json
from hashlib import sha256
from statistics import mean
import unittest

from weighted import (
    ARCHIVE,
    CASES,
    PROFILE,
    REFERENCE,
    REPORT,
    STA,
    baseline,
    catalog,
    check_archive,
    check_bounds,
    final4,
    gains,
    rtl,
    score,
    select,
)


class WeightedTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pool = list(catalog())
        cls.best = select(cls.pool)
        cls.report = json.loads(REPORT.read_text())

    def test_weighting(self):
        # Increasing area 6% and reducing delay 40% gains 9 points.
        # Normalize sums of the two flows, even with different baselines.
        base = [[25, 100, 90], [75, 200, 190]]
        cand = [[25, 80, 75], [81, 100, 85]]
        self.assertEqual(gains(cand, base), (-6, 40))
        self.assertEqual(score(cand, base), 9)
        self.assertEqual(score(base, base), 0)
        self.assertEqual(score([[25, 80, 20], [81, 100, 10]], base), 9)
        with self.assertRaises(ValueError):
            score([[25, 80, 75]], base)

    def test_archive_and_upper_bounds(self):
        check_archive(final4.read(ARCHIVE))
        self.assertGreater(check_bounds(self.best), 0)
        for r in self.pool:
            for _, cell, pin in r["metrics"]:
                self.assertGreaterEqual(cell, pin)

    def test_maximum(self):
        # Independent calculation via normalized cost, with no individual
        # area or timing floor or rounding before the selection.
        def cost(row):
            i = row["case"]

            def ratio(j):
                return sum(x[j] for x in row["metrics"]) / sum(x[j] for x in baseline(i))

            return 0.5 * ratio(0) + 0.3 * ratio(1)

        for i, r in enumerate(self.best, 1):
            self.assertEqual(i, r["case"])
            self.assertAlmostEqual(
                cost(r), min(cost(x) for x in self.pool if x["case"] == i), places=12
            )
        previous = json.loads(final4.REPORT.read_text())
        old_max = max(
            mean(score(row[name]["flows"], baseline(row["case"])) for row in previous["rows"])
            for name in previous["mean_gain_pct"]
        )
        new = mean(score(r["metrics"], baseline(r["case"])) for r in self.best)
        self.assertGreater(new, old_max)

    def test_exact_deliverables(self):
        data = self.report
        for k in (
            "mapper",
            "verifier",
            "liberty_sha256",
            "specify_sha256",
            "metrics",
            "flow_order",
            "baseline_mape_pct",
        ):
            self.assertEqual(data[k], REFERENCE[k])
        self.assertEqual(list(data["mean_gain_pct"]), [PROFILE])
        for i, r, row in zip(CASES, self.best, data["rows"], strict=True):
            self.assertEqual(row["case"], i)
            self.assertEqual(row["original"], REFERENCE["rows"][i - 1]["original"])
            measured = row[PROFILE]
            path = STA / PROFILE / f"case{i}.v"
            self.assertEqual(path.read_text(), rtl(r))
            self.assertEqual(sha256(path.read_bytes()).hexdigest(), measured["sha256"])
            self.assertEqual(r["metrics"], measured["flows"], i)
            self.assertGreater(score(measured["flows"], baseline(i)), 0)
            for (_, main, pin), (_, base_main, base_pin) in zip(
                measured["flows"], baseline(i), strict=True
            ):
                self.assertLess(main, base_main)
                self.assertLess(pin, base_pin)
            for value, display in zip(gains(r["metrics"], baseline(i)), measured["gain"]):
                self.assertAlmostEqual(float(value), display, delta=0.0000051)
            evidence = measured["proof"]
            self.assertTrue(evidence["formal"] and evidence["stress"])
            self.assertEqual(len(set(evidence["vcd_seeds_passed"])), 2)
            if i in (2, 3, 7):
                self.assertIn("PASS", evidence["override"])


if __name__ == "__main__":
    unittest.main()
