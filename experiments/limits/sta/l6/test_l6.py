"""Check the L6 measurements independently of the synthesis cache."""

import json
from statistics import mean
import unittest

from final6 import (
    ARCHIVE,
    PROFILE,
    REFERENCE,
    REPORT,
    RESULTS,
    STA,
    audit,
    baseline,
    catalog,
    check_bounds,
    digest,
    prev,
    rtl,
    score,
    select,
)
from sensitivity6 import SENSITIVITY, pairs


def weighted_gain(candidate, original):
    def reduction(j):
        return 1 - sum(f[j] for f in candidate) / sum(f[j] for f in original)

    return 50 * reduction(0) + 30 * reduction(1)


class FinalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pool = list(catalog())
        cls.best = select(cls.pool)
        cls.report = json.loads(REPORT.read_text())
        cls.previous = json.loads(prev.REPORT.read_text())

    def test_archive(self):
        audit(prev.final4.read(ARCHIVE))
        self.assertEqual(check_bounds(self.best), 7522)
        for row in self.pool:
            for area, cell, pin in row["metrics"]:
                self.assertGreaterEqual(cell, pin)
                self.assertGreater(min(area, pin), 0)

    def test_weighted_maximum(self):
        values = []
        for i, row in enumerate(self.best, 1):
            self.assertEqual(i, row["case"])
            b = baseline(i)
            value = score(row["metrics"], b)
            maximum = max(weighted_gain(x["metrics"], b) for x in self.pool if x["case"] == i)
            self.assertAlmostEqual(float(value), maximum, places=11)
            old = self.previous["rows"][i - 1][prev.PROFILE]["flows"]
            self.assertGreaterEqual(value, score(old, b))
            values.append(value)
        self.assertAlmostEqual(float(mean(values)), 18.463352, places=6)

    def test_published_files(self):
        abc = json.loads((RESULTS / "l6_abc.json").read_text())
        for key in (
            "mapper",
            "verifier",
            "flow_order",
            "liberty_sha256",
            "specify_sha256",
            "metrics",
            "baseline_mape_pct",
        ):
            self.assertEqual(self.report[key], REFERENCE[key])
        self.assertEqual(list(self.report["mean_gain_pct"]), [PROFILE])
        for i, (winner, r, cross) in enumerate(
            zip(self.best, self.report["rows"], abc["rows"], strict=True), 1
        ):
            self.assertEqual((r["case"], cross["case"]), (i, i))
            self.assertEqual(r["original"], REFERENCE["rows"][i - 1]["original"])
            live = r[PROFILE]
            body = (STA / PROFILE / f"case{i}.v").read_text()
            self.assertEqual(body, rtl(winner))
            self.assertEqual(digest(body), live["sha256"])
            self.assertEqual(digest(body), cross["candidate"]["sha256"])
            self.assertEqual(winner["metrics"], live["flows"], i)
            self.assertTrue(live["proof"]["formal"] and live["proof"]["stress"])
            self.assertEqual(len(set(live["proof"]["vcd_seeds_passed"])), 2)
            if i in (2, 3, 7):
                self.assertIn("PASS", live["proof"]["override"])

    def test_sensitivity(self):
        s = json.loads(SENSITIVITY.read_text())
        for path in (prev.REPORT, REPORT):
            self.assertEqual(digest(path.read_text()), s["reports"][path.name])
        self.assertEqual(len(s["summary"]), 28)
        self.assertEqual(s["summary"], list(pairs(s["measurements"])))
        self.assertEqual(s["summary"][0]["pair"], self.report["flow_order"])
        self.assertEqual(s["summary"][0]["baseline_mape_pct"], REFERENCE["baseline_mape_pct"])
        self.assertEqual(s["summary"][0][PROFILE], 18.463352)
        previous_audit = json.loads((RESULTS / "l4_alignment.json").read_text())
        self.assertEqual(s["recipes"], previous_audit["recipes"])
        for f, rows in s["measurements"].items():
            for i, row in enumerate(rows):
                self.assertEqual(row["original"], previous_audit["measurements"][f][i]["original"])
                if f in self.report["flow_order"]:
                    j = self.report["flow_order"].index(f)
                    for name, report in ((PROFILE, self.report), (prev.PROFILE, self.previous)):
                        self.assertEqual(row[name], report["rows"][i][name]["flows"][j])


if __name__ == "__main__":
    unittest.main()
