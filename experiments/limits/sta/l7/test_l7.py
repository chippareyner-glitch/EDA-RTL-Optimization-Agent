"""Independent checks of the frozen selection, delivered netlists and functional evidence."""

import json
from statistics import mean
import unittest

from final7 import ARCHIVE, FAMILIES, FOLDER, PROFILE, REPORT, RESULTS, STA, catalog, old, rtl
from sensitivity6 import SENSITIVITY, pairs
from weighted import REFERENCE, baseline, check_bounds, final4, score, select


def gain(metrics, ref):
    def relative(n):
        return sum(x[n] for x in metrics) / sum(x[n] for x in ref)

    return 80 - 50 * relative(0) - 30 * relative(1)


class L7Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pool = list(catalog())
        cls.best = select(cls.pool)
        cls.measured = json.loads(REPORT.read_text())
        cls.previous = json.loads(old.REPORT.read_text())

    def test_archive(self):
        old.audit(final4.read(ARCHIVE), FAMILIES, FOLDER)
        self.assertEqual(check_bounds(self.best), 7522)
        for row in self.pool:
            for a, t, p in row["metrics"]:
                self.assertGreaterEqual(t, p)
                self.assertGreater(min(a, p), 0)

    def test_optimum(self):
        improved = []
        for i, r in enumerate(self.best, 1):
            b = baseline(i)
            optimum = max(gain(x["metrics"], b) for x in self.pool if x["case"] == i)
            value = score(r["metrics"], b)
            self.assertAlmostEqual(float(value), optimum, places=11)
            last = self.previous["rows"][i - 1][old.PROFILE]["flows"]
            self.assertGreaterEqual(value, score(last, b))
            improved.append(value - score(last, b))
        self.assertGreater(mean(improved), 0)

    def test_rtl(self):
        for k in (
            "mapper",
            "verifier",
            "flow_order",
            "liberty_sha256",
            "specify_sha256",
            "metrics",
            "baseline_mape_pct",
        ):
            self.assertEqual(self.measured[k], REFERENCE[k])
        self.assertEqual(list(self.measured["mean_gain_pct"]), [PROFILE])
        abc = json.loads((RESULTS / "l7_abc.json").read_text())
        for i, (r, meas, cross) in enumerate(
            zip(self.best, self.measured["rows"], abc["rows"], strict=True), 1
        ):
            self.assertEqual((i, i, i), (r["case"], meas["case"], cross["case"]))
            self.assertEqual(meas["original"], REFERENCE["rows"][i - 1]["original"])
            s = (STA / PROFILE / f"case{i}.v").read_text()
            self.assertEqual(s, rtl(r))
            design = meas[PROFILE]
            self.assertEqual(old.digest(s), design["sha256"])
            self.assertEqual(cross["candidate"]["sha256"], design["sha256"])
            self.assertEqual(design["flows"], r["metrics"], i)
            evidence = design["proof"]
            self.assertTrue(evidence["formal"] and evidence["stress"])
            self.assertEqual(len(set(evidence["vcd_seeds_passed"])), 2)
            if i in (2, 3, 7):
                self.assertIn("PASS", evidence["override"])

    def test_cross_check(self):
        current = json.loads((RESULTS / "l7_sensitivity.json").read_text())
        earlier = json.loads(SENSITIVITY.read_text())
        for p in (old.REPORT, REPORT):
            self.assertEqual(old.digest(p.read_text()), current["reports"][p.name])
        self.assertEqual(current["recipes"], earlier["recipes"])
        self.assertEqual(len(current["summary"]), 28)
        self.assertEqual(
            current["summary"], list(pairs(current["measurements"], (old.PROFILE, PROFILE)))
        )
        for f, rows in current["measurements"].items():
            for i, r in enumerate(rows):
                for name in ("original", old.PROFILE):
                    self.assertEqual(r[name], earlier["measurements"][f][i][name])
                if f in self.measured["flow_order"]:
                    j = self.measured["flow_order"].index(f)
                    self.assertEqual(r[PROFILE], self.measured["rows"][i][PROFILE]["flows"][j])
        score_new = mean(gain(r["metrics"], baseline(r["case"])) for r in self.best)
        self.assertAlmostEqual(current["summary"][0][PROFILE], score_new, places=6)


if __name__ == "__main__":
    unittest.main()
