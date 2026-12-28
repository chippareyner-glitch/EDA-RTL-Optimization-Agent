"""Independent checks of the frozen selection, delivered netlists and functional evidence."""

import json
from statistics import mean
import unittest

from final8 import ARCHIVE, FAMILIES, FOLDER, PROFILE, REPORT, RESULTS, STA, catalog, old, rtl
from sensitivity6 import pairs
import final6 as common
from weighted import REFERENCE, baseline, check_bounds, final4, score, select

SENSITIVITY = RESULTS / "l7_sensitivity.json"


def gain(metrics, ref):
    def relative(n):
        return sum(x[n] for x in metrics) / sum(x[n] for x in ref)

    return 80 - 50 * relative(0) - 30 * relative(1)


class L8Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pool = list(catalog())
        cls.best = select(cls.pool)
        cls.measured = json.loads(REPORT.read_text())
        cls.previous = json.loads(old.REPORT.read_text())

    def test_archive(self):
        common.audit(final4.read(ARCHIVE), FAMILIES, FOLDER)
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
        abc = json.loads((RESULTS / "l8_abc.json").read_text())
        for i, (r, meas, cross) in enumerate(
            zip(self.best, self.measured["rows"], abc["rows"], strict=True), 1
        ):
            self.assertEqual((i, i, i), (r["case"], meas["case"], cross["case"]))
            self.assertEqual(meas["original"], REFERENCE["rows"][i - 1]["original"])
            s = (STA / PROFILE / f"case{i}.v").read_text()
            self.assertEqual(s, rtl(r))
            design = meas[PROFILE]
            self.assertEqual(common.digest(s), design["sha256"])
            self.assertEqual(cross["candidate"]["sha256"], design["sha256"])
            self.assertEqual(design["flows"], r["metrics"], i)
            evidence = design["proof"]
            self.assertTrue(evidence["formal"] and evidence["stress"])
            self.assertEqual(len(set(evidence["vcd_seeds_passed"])), 2)
            if i in (2, 3, 7):
                self.assertIn("PASS", evidence["override"])

    def test_budget_replay(self):
        from replay import summarize

        replayed = json.loads((RESULTS / "l8_replay.json").read_text())
        for n in (7, 8):
            self.assertEqual(summarize(n), replayed[f"l{n}"])
        self.assertEqual(
            sum(d["distinct"] for d in replayed["l8"]["families"].values()),
            len({r["hash"] for r in final4.read(ARCHIVE)}),
        )

    def test_rule_evidence(self):
        trial = json.loads((RESULTS / "l8_transfer.json").read_text())

        def gain_pp(ref, candidate):
            return (
                80
                - 50 * candidate["area"] / ref["area"]
                - 30 * candidate["delay_ps"] / ref["delay_ps"]
            )

        by_name = {r["top"]: r for r in trial["synthetic"]}
        self.assertEqual(len(trial["synthetic"]), 12)
        for width in (8, 16, 32, 64):
            for style in ("operator", "stages", "slices"):
                r = by_name[f"shift_{width}_{style}"]
                self.assertTrue("proved" in r["proof"] or "verified" in r["proof"])
                ref, c = r["baseline"], r["candidate"]
                self.assertAlmostEqual(gain_pp(ref, c), r["gain_pp"], delta=0.0000051)
                self.assertEqual(
                    r["accepted_over_input"],
                    r["gain_pp"] > 0 and c["area"] <= ref["area"] and c["delay_ps"] <= ref["delay_ps"],
                )
        before, after = (trial["agent"][key] for key in ("before", "after"))
        for run in [before, after]:
            self.assertEqual(run["source_sha256"], self.measured["rows"][0]["original"]["sha256"])
            self.assertEqual((run["backend"], run["api_attempts"]), ("local", 0))
            self.assertIn("[PASS]", run["final_checks"]["simulation"])
            self.assertIn("verified", run["final_checks"]["formal"])
            self.assertAlmostEqual(
                gain_pp(run["baseline"], run["final"]), run["gain_pp"], delta=0.0000051
            )
        self.assertEqual(before["baseline"], after["baseline"])
        self.assertFalse(before["rule"])
        self.assertGreater(after["gain_pp"], before["gain_pp"])
        (rule,) = after["rule"]
        self.assertTrue(rule["accepted"] and rule["verified"])
        self.assertEqual(rule["metrics"], after["final"])

    def test_cross_check(self):
        current = json.loads((RESULTS / "l8_sensitivity.json").read_text())
        earlier = json.loads(SENSITIVITY.read_text())
        for p in (old.REPORT, REPORT):
            self.assertEqual(common.digest(p.read_text()), current["reports"][p.name])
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
