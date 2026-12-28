"""Independent checks of the frozen selection, delivered netlists and functional evidence."""

import json
from statistics import mean
import unittest

from final9 import ARCHIVE, FAMILIES, FOLDER, PROFILE, REPORT, RESULTS, STA, catalog, old, rtl
from sensitivity6 import pairs
import final6 as common
from weighted import REFERENCE, baseline, check_bounds, final4, score, select

SENSITIVITY = RESULTS / "l8_sensitivity.json"


def gain(metrics, ref):
    def relative(n):
        return sum(x[n] for x in metrics) / sum(x[n] for x in ref)

    return 80 - 50 * relative(0) - 30 * relative(1)


class L9Tests(unittest.TestCase):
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
        abc = json.loads((RESULTS / "l9_abc.json").read_text())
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
        from lessons import journal

        records = list(final4.read(ARCHIVE))
        entries = journal(records)
        self.assertEqual(entries, json.loads((RESULTS / "l9_lessons.json").read_text()))
        self.assertEqual([e["family"] for e in entries], list(FAMILIES))
        self.assertEqual(sum(e["trials"] for e in entries), len(records))
        for item in entries:
            self.assertTrue(item["hypothesis"] and item["guard"] and item["guidance"])
            self.assertEqual(item["above_l8"] > 0, item["delta_pp"] > 0)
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

    def test_rule_evidence(self):
        trial = json.loads((RESULTS / "l9_transfer.json").read_text())

        def gain_pp(ref, candidate):
            return (
                80
                - 50 * candidate["area"] / ref["area"]
                - 30 * candidate["delay_ps"] / ref["delay_ps"]
            )

        modes = ("share-carry-borrow", "share-borrow-compare")
        by_name = {(r["top"], r["mode"]): r for r in trial["synthetic"]}
        self.assertEqual(len(trial["synthetic"]), 32)
        for width in (7, 12, 20, 28, 36, 16, 24, 32):
            for style in ("clear", "keep"):
                name = f"route_{width}_{style}"
                left, right = (by_name[name, mode] for mode in modes)
                self.assertEqual(left["baseline"], right["baseline"])
                self.assertEqual(left["original_sha256"], right["original_sha256"])
                self.assertNotEqual(left["candidate_sha256"], right["candidate_sha256"])
                for r in (left, right):
                    self.assertTrue("proved" in r["proof"] or "verified" in r["proof"])
                    ref, c = r["baseline"], r["candidate"]
                    self.assertAlmostEqual(gain_pp(ref, c), r["gain_pp"], delta=0.0000051)
                    self.assertEqual(
                        r["accepted_over_input"],
                        gain_pp(ref, c) > 0
                        and c["area"] <= ref["area"]
                        and c["delay_ps"] <= ref["delay_ps"],
                    )
        before, after = (trial["agent"][key] for key in ("before", "after"))
        for run in [before, after]:
            self.assertEqual(run["source_sha256"], self.measured["rows"][2]["original"]["sha256"])
            self.assertEqual((run["backend"], run["api_attempts"]), ("local", 0))
            self.assertIn("[PASS]", run["final_checks"]["simulation"])
            self.assertIn("proved", run["final_checks"]["formal"])
            self.assertAlmostEqual(
                gain_pp(run["baseline"], run["final"]), run["gain_pp"], delta=0.0000051
            )
        self.assertEqual(before["baseline"], after["baseline"])
        self.assertFalse(before["rule"])
        self.assertGreater(after["gain_pp"], before["gain_pp"])
        self.assertEqual([r["source"] for r in after["rule"]], list(modes))
        selected, rejected = after["rule"]
        self.assertTrue(selected["accepted"] and selected["verified"])
        self.assertFalse(rejected["accepted"])
        self.assertLess(
            gain_pp(after["baseline"], rejected["metrics"]),
            gain_pp(after["baseline"], selected["metrics"]),
        )
        self.assertLessEqual(
            gain_pp(after["baseline"], selected["metrics"]), after["gain_pp"] + 0.00001
        )

    def test_agent_artifacts_under_sta(self):
        data = json.loads((RESULTS / "l9_transfer_sta.json").read_text())
        abc = json.loads((RESULTS / "l9_transfer.json").read_text())["agent"]
        for k in ("mapper", "liberty_sha256", "specify_sha256", "flow_order"):
            self.assertEqual(data[k], REFERENCE[k])
        rows = data["rows"]
        self.assertEqual(rows["original"]["flows"], baseline(3))
        self.assertEqual(rows["original"]["sha256"], abc["before"]["source_sha256"])
        self.assertEqual(
            set(rows), {"original", "before", "after", *(r["source"] for r in abc["after"]["rule"])}
        )
        for tag, row in rows.items():
            self.assertAlmostEqual(row["gain_pp"], gain(row["flows"], baseline(3)), delta=5.1e-7)
            if tag in abc:
                self.assertEqual(row["sha256"], abc[tag]["final_sha256"])
            if tag != "original":
                proof = row["proof"]
                self.assertTrue(proof["formal"] and proof["stress"])
                self.assertEqual(len(set(proof["vcd_seeds_passed"])), 2)
                self.assertIn("PASS", proof["override"])
        self.assertGreater(rows["after"]["gain_pp"], rows["before"]["gain_pp"])

    def test_gate_sweep(self):
        agent = json.loads((RESULTS / "l9_transfer.json").read_text())["agent"]["after"]
        sta = json.loads((RESULTS / "l9_transfer_sta.json").read_text())["rows"]
        base = agent["baseline"]
        seen = set()
        for start, end in (("calibration", "polish"), ("neighbors", "neighbors_polished")):
            first, second = (
                json.loads((RESULTS / f"l9_{tag}.json").read_text()) for tag in (start, end)
            )
            self.assertEqual(first["baseline_sta"], baseline(3))
            self.assertEqual(first["baseline_abc"], base)
            self.assertEqual(first["fields"], ["group", "first", "high", "polarity", "use_x"])
            raw, polished = first["rows"], second["rows"]
            self.assertEqual([r["params"] for r in raw], [r["params"] for r in polished])
            for r in raw:
                self.assertNotIn(tuple(r["params"]), seen)
                seen.add(tuple(r["params"]))
            for run in (first, second):
                rows = run["rows"]
                lesson = run["lesson"]
                self.assertEqual(lesson["admitted"], sum(r["abc_ok"] for r in rows))
                for r in rows:
                    m = r["abc"]
                    abc = 80 - 50 * m["area"] / base["area"] - 30 * m["delay_ps"] / base["delay_ps"]
                    # ppa_cost rounds the normalized cost to nine decimal places before subtraction.
                    cost = round(
                        0.5 * (m["area"] / base["area"]) + 0.3 * (m["delay_ps"] / base["delay_ps"]), 9
                    )
                    self.assertEqual(round(100 * (0.8 - cost), 6), r["abc_pp"])
                    self.assertEqual(
                        r["abc_ok"],
                        abc > 0 and m["area"] <= base["area"] and m["delay_ps"] <= base["delay_ps"],
                    )
                    self.assertAlmostEqual(gain(r["flows"], baseline(3)), r["sta_pp"], delta=5.1e-7)
                a = max((r for r in rows if r["abc_ok"]), key=lambda r: r["abc_pp"])
                b = max(rows, key=lambda r: r["sta_pp"])
                for label, chosen in (("abc_choice", a), ("sta_choice", b)):
                    self.assertEqual(lesson[label], chosen["params"])
                    self.assertIn("PASS", chosen["proof"]["override"])
                if run is first:
                    for label, chosen, metric in (
                        ("abc_choice_on_sta", a, "sta_pp"),
                        ("sta_choice_on_abc", b, "abc_pp"),
                    ):
                        self.assertEqual(
                            lesson["ranks"][label],
                            sorted(rows, key=lambda r: -r[metric]).index(chosen) + 1,
                        )
                else:
                    for metric in ("sta", "abc"):
                        self.assertEqual(
                            lesson[metric + "_increases"],
                            sum(s[metric + "_pp"] > r[metric + "_pp"] for r, s in zip(raw, polished)),
                        )
            if start == "calibration":
                self.assertEqual(len(raw), 105)
                for rows, key in ((raw, "share-carry-borrow"), (polished, "after")):
                    self.assertTrue(
                        any(
                            r["sha256"] == sta[key]["sha256"] and r["flows"] == sta[key]["flows"]
                            for r in rows
                        )
                    )

    def test_extended_run(self):
        direct = json.loads((RESULTS / "l9_transfer.json").read_text())
        extra = json.loads((RESULTS / "l9_extended.json").read_text())
        evidence = json.loads((RESULTS / "l9_extended_sta.json").read_text())
        for k in ("mapper", "liberty_sha256", "specify_sha256", "flow_order"):
            self.assertEqual(evidence[k], REFERENCE[k])
        self.assertEqual(direct["agent"]["before"], extra["agent"]["before"])
        run = extra["agent"]["after"]
        rows = evidence["rows"]
        self.assertEqual((run["backend"], run["api_attempts"]), ("local", 0))
        self.assertEqual(rows["after"]["sha256"], run["final_sha256"])
        self.assertEqual(rows["original"]["sha256"], run["source_sha256"])
        self.assertEqual(run["baseline"], direct["agent"]["before"]["baseline"])
        self.assertIn("proved", run["final_checks"]["formal"])
        self.assertIn("[PASS]", run["final_checks"]["simulation"])
        self.assertGreater(run["gain_pp"], direct["agent"]["after"]["gain_pp"])
        base = run["baseline"]

        def calc(m):
            return 80 - 50 * m["area"] / base["area"] - 30 * m["delay_ps"] / base["delay_ps"]

        self.assertAlmostEqual(calc(run["final"]), run["gain_pp"], delta=5.1e-6)
        modes = [r["source"] for r in run["rule"]]
        self.assertEqual(
            modes,
            ["share-carry-borrow", "share-borrow-compare", "short-carry-bypass", "map-carry-bypass"],
        )
        for r in run["rule"]:
            self.assertLessEqual(calc(r["metrics"]), run["gain_pp"] + 1e-5)
            if r["accepted"]:
                self.assertTrue(r["verified"])
        for tag, grid in zip(modes[2:], ("neighbors", "neighbors_polished")):
            data = json.loads((RESULTS / f"l9_{grid}.json").read_text())
            self.assertTrue(
                any(
                    r["sha256"] == rows[tag]["sha256"]
                    and r["flows"] == rows[tag]["flows"]
                    and r["abc"] == next(q["metrics"] for q in run["rule"] if q["source"] == tag)
                    for r in data["rows"]
                )
            )
        options = ["original", "after", *modes]
        self.assertEqual(set(rows), set(options) | {"before"})
        for k, r in rows.items():
            self.assertAlmostEqual(gain(r["flows"], baseline(3)), r["gain_pp"], delta=5.1e-7)
            if k != "original":
                self.assertTrue(r["proof"]["formal"] and r["proof"]["stress"])
                self.assertIn("PASS", r["proof"]["override"])
                self.assertEqual(len(set(r["proof"]["vcd_seeds_passed"])), 2)
        self.assertEqual(
            evidence["selected"], max(options, key=lambda k: score(rows[k]["flows"], baseline(3)))
        )
        for tag in ("after", evidence["selected"]):
            self.assertEqual(common.digest(evidence["deliveries"][tag]), rows[tag]["sha256"])
        variants = direct["synthetic"] + extra["synthetic"]
        self.assertEqual(len(variants), 64)
        originals = {r["top"]: r for r in direct["synthetic"]}
        self.assertEqual(
            {(r["top"], r["mode"]) for r in variants},
            {(name, mode) for name in originals for mode in modes},
        )
        for r in extra["synthetic"]:
            ref = originals[r["top"]]
            self.assertEqual(ref["original_sha256"], r["original_sha256"])
            self.assertEqual(ref["baseline"], r["baseline"])
            self.assertTrue("proved" in r["proof"] or "verified" in r["proof"])
            base, c = r["baseline"], r["candidate"]
            self.assertAlmostEqual(calc(c), r["gain_pp"], delta=5.1e-6)
            self.assertEqual(
                r["accepted_over_input"],
                calc(c) > 0 and c["area"] <= base["area"] and c["delay_ps"] <= base["delay_ps"],
            )

    def test_cross_check(self):
        current = json.loads((RESULTS / "l9_sensitivity.json").read_text())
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
