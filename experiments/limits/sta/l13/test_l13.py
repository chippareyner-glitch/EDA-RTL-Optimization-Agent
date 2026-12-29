"""Independent checks of the frozen selection, delivered netlists and functional evidence."""

import json
from statistics import mean
import unittest

from final13 import ARCHIVE, FAMILIES, FOLDER, PROFILE, REPORT, RESULTS, STA, catalog, old, rtl
from sensitivity6 import pairs
import final6 as common
from weighted import REFERENCE, baseline, check_bounds, final4, score, select

SENSITIVITY = RESULTS / "l12_sensitivity.json"


def gain(metrics, ref):
    def relative(n):
        return sum(x[n] for x in metrics) / sum(x[n] for x in ref)

    return 80 - 50 * relative(0) - 30 * relative(1)


class L13Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pool = list(catalog())
        cls.best = select(cls.pool)
        cls.measured = json.loads(REPORT.read_text())
        cls.previous = json.loads(old.REPORT.read_text())

    def test_directed_evidence(self):
        from extra13 import evidence, ADDER, RADIX, GOLD

        report = json.loads((RESULTS / "l13_extra.json").read_text())
        expected = [
            evidence(
                i,
                (GOLD / f"case{i}/rtl.v").read_text(),
                (STA / PROFILE / f"case{i}.v").read_text(),
                stimulus,
            )
            for i, stimulus in ((7, ADDER), (8, RADIX))
        ]
        self.assertEqual(report, expected)

    def test_phase_cycles(self):
        from phase_cycles import cycles

        for width, expected in ((1, 1), (2, 1), (3, 2), (4, 16)):
            n = 1 << width
            walks = list(cycles(width))
            self.assertEqual(len(walks), expected)
            self.assertEqual(len(set(walks)), expected)
            for walk in walks:
                self.assertEqual(walk[0], 0)
                self.assertEqual(sorted(walk), list(range(n)))
                for a, b in zip(walk, walk[1:] + (0,)):
                    self.assertEqual((a * 2) % n, b & ~1)
        with self.assertRaises(ValueError):
            list(cycles(0))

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
        abc = json.loads((RESULTS / "l13_abc.json").read_text())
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

    def test_lessons(self):
        from log13 import journal

        records = list(final4.read(ARCHIVE))
        entries = journal(records)
        self.assertEqual(entries, json.loads((RESULTS / "l13_lessons.json").read_text()))
        self.assertEqual([e["family"] for e in entries], list(FAMILIES))
        self.assertEqual(sum(e["trials"] for e in entries), len(records))
        for item in entries:
            self.assertTrue(item["hypothesis"] and item["guard"] and item["guidance"])
            self.assertEqual(item["net_gain_pp"], max(item["incremental_pp"], 0))
            self.assertEqual(item["retained"] == item["family"], item["action"] == "advance_to_proof")
            self.assertEqual(item["above_l12"] > 0, item["delta_pp"] > 0)
        for i in {e["case"] for e in entries}:
            last = [e for e in entries if e["case"] == i][-1]
            self.assertAlmostEqual(
                (
                    max(e["best_pp"] for e in entries if e["case"] == i)
                    if last["retained"] != old.PROFILE
                    else last["prior_pp"]
                ),
                float(score(self.best[i - 1]["metrics"], baseline(i))),
                delta=0.0000006,
            )

        self.assertAlmostEqual(
            sum(e["net_gain_pp"] for e in entries) / 8,
            mean(
                float(
                    score(r["metrics"], baseline(i))
                    - score(self.previous["rows"][i - 1][old.PROFILE]["flows"], baseline(i))
                )
                for i, r in enumerate(self.best, 1)
            ),
            delta=1.0e-6,
        )

    def test_smoke_coverage(self):
        from smoke13 import CYCLES, GOLD, SEED, harness
        from final6 import digest

        report = json.loads((RESULTS / "l13_smoke.json").read_text())
        self.assertEqual(report["seed"], SEED)
        grouped = {}
        for row in final4.read(ARCHIVE):
            grouped.setdefault(row["case"], set()).add(row["hash"])
        self.assertEqual([r["case"] for r in report["rows"]], sorted(grouped))
        for item in report["rows"]:
            i = item["case"]
            self.assertEqual(item["cycles"], CYCLES[i])
            self.assertEqual(item["distinct"], len(grouped[i]))
            self.assertEqual(item["ref_sha256"], digest((GOLD / f"case{i}/rtl.v").read_text()))
            self.assertEqual(item["stimuli_sha256"], digest(harness(i, [])))
            self.assertEqual(item["pool_sha256"], digest("".join(sorted(grouped[i]))))

    def test_reset_counterexamples(self):
        from smoke13 import simulate

        from crossbar8 import build

        case = build(47, 2, 3, 0, guard_reset=False)
        sha = common.digest(case)
        self.assertEqual(sha, "07eda9fd489366e5262b996dd7532bb5f1fac7e112eae62440efbc05740fddff")
        with self.assertRaisesRegex(ValueError, f"case8 {sha} step=0 "):
            simulate((8, [(sha, case)]))
        simulate((8, [("fixed", build(47, 2, 3, 0))]))

        for rejected in json.loads((RESULTS / "l10_rejected.json").read_text()):
            candidate = rejected["candidate"]
            source = common.render(dict(rejected, hash=candidate), ("tailbound8", "bitwrite8"))
            with self.assertRaisesRegex(ValueError, f"case8 {candidate} step=1 "):
                simulate((8, [(candidate, source)]))

    def test_external_replay(self):
        data = json.loads((RESULTS / "l13_native.json").read_text())
        self.assertEqual(data["report_sha256"], common.digest(REPORT.read_text()))
        for key in ("mapper", "flow_order", "liberty_sha256"):
            self.assertEqual(data[key], self.measured[key])
        self.assertEqual(data["specify_sha256"], self.measured["specify_sha256"]["cell33"])
        rows = self.measured["rows"]
        for ref, row in zip(rows, data["rows"], strict=True):
            self.assertEqual(ref["case"], row["case"])
            for design in ("original", PROFILE):
                self.assertEqual(row["flows"][design], [m[:2] for m in ref[design]["flows"]])
            score_pp = gain(ref[PROFILE]["flows"], ref["original"]["flows"])
            self.assertAlmostEqual(row["pp"], score_pp, places=8)
        self.assertAlmostEqual(mean(r["pp"] for r in data["rows"]), data["mean_pp"], places=7)

    def test_cross_check(self):
        current = json.loads((RESULTS / "l13_sensitivity.json").read_text())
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
