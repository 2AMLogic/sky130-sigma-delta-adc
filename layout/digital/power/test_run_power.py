"""Tests for the decimator power bench's record and its admission gates. Run:
python3 -I -m unittest discover -s layout/digital/power -p 'test_run_power.py'

No klt, no OpenROAD, no simulator: the inputs are the committed evidence, and
each gate is checked against a mutated copy of it, so a gate that cannot fail
is what these tests would find. What is pinned:

- the stand-in map in run_power.py is the normative table in layout/README.md
  (DR-008), and it splits the 45 DR-002 points into ten with a liberty
  stand-in and 35 without;
- each committed `klt sta` request is the STA of record plus its anchor's own
  activity pair, and the record's 35 misses are the 35 points without a
  stand-in, each recorded as a miss with its reason;
- the seven reports time the design exactly as the parasitic-annotated STA
  does at every corner: the activity pair moves power, not timing;
- record_problems admits the committed evidence and refuses each of: a
  missing point, a moved miss count, a foreign activity basis, another SPEF,
  an incomplete annotation, an unconstrained corner, a failed bench row, a
  report that is not the committed bytes.
"""
import json
import pathlib
import re
import sys
import unittest

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parents[2]
sys.path.insert(0, str(HERE))

import make_vectors as mv  # noqa: E402
import run_power as rp  # noqa: E402


def committed():
    activity = json.loads(rp.ACTIVITY_RECORD.read_text())
    power = json.loads(rp.POWER_RECORD.read_text())
    anchors = mv.anchors()
    reports = {a["id"]: json.loads(rp.sta_report_path(a["id"]).read_text()) for a in anchors}
    shas = {a: rp.sha256(rp.sta_report_path(a)) for a in reports}
    return activity, power, reports, shas


def readme_map():
    text = (REPO / "layout/README.md").read_text()
    rows = re.findall(r"^\| `([A-Za-z0-9_]+)` \| (\w+) / (-?\d+) C / ([\d.]+) V \|", text, re.M)
    return {corner: (process, int(temp), float(volt)) for corner, process, temp, volt in rows}


class StandIns(unittest.TestCase):
    def test_the_map_is_the_readme_table(self):
        self.assertEqual(rp.STAND_INS, readme_map())
        self.assertEqual(len(rp.STAND_INS), 10)

    def test_the_map_is_the_declared_corner_set_in_order(self):
        corners = json.loads(rp.STA_REQUEST.read_text())["pdk"]["corners"]
        self.assertEqual(list(rp.STAND_INS), corners)
        self.assertEqual(power_corners(), corners)

    def test_forty_five_points_split_ten_and_thirty_five(self):
        points = set(rp.dr002_points())
        self.assertEqual(len(points), 45)
        self.assertLessEqual(set(rp.STAND_INS.values()), points)
        self.assertEqual(len(points - set(rp.STAND_INS.values())), 35)

    def test_each_point_id_reads_like_the_stand_in_map(self):
        self.assertEqual(mv.point_id("ss", -40, 1.62), "ss/-40C/1.62V")
        self.assertEqual(mv.point_id("tt", 27, 1.8), "tt/27C/1.80V")


def power_corners():
    return json.loads(rp.POWER_RECORD.read_text())["liberty_corners"]


class CommittedEvidence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.activity, cls.power, cls.reports, cls.shas = committed()

    def test_admits(self):
        self.assertEqual(rp.record_problems(self.power, self.activity, self.reports,
                                            rp.sha256(rp.SPEF), self.shas), [])

    def test_the_points_are_the_grid_with_the_misses_recorded(self):
        rows = self.power["points"]
        self.assertEqual([r["id"] for r in rows],
                         [mv.point_id(*p) for p in rp.dr002_points()])
        misses = [r for r in rows if r["status"] == "miss"]
        self.assertEqual(len(misses), 35)
        self.assertEqual({r["liberty_corner"] for r in misses}, {None})
        self.assertTrue(all(r["p_dig_mw"] is None and r["reason"] == rp.MISS for r in misses))
        reported = [r for r in rows if r["status"] == "reported"]
        self.assertEqual(len(reported), 10)
        self.assertEqual(sum(r["vector_match"] for r in reported), 5)
        self.assertTrue(all(r["p_dig_mw"] is not None for r in reported))

    def test_every_report_is_the_sta_of_record_plus_its_own_activity(self):
        sta = json.loads(rp.STA_REQUEST.read_text())
        for vector in self.power["vectors"]:
            anchor = vector["anchor"]
            request = json.loads(rp.sta_request_path(anchor).read_text())
            block = self.activity["anchors"][anchor]
            self.assertEqual(request, rp.sta_request(block["activity"], block["duty"]), anchor)
            self.assertEqual(request["pdk"], sta["pdk"])
            self.assertEqual(request["constraints"]["clock_period_ns"], 195.3125)
            self.assertTrue(request["constraints"]["propagated_clock"])
            self.assertEqual(request["spef"], "../decimator.spef")
            for corner in self.reports[anchor]["corners"]:
                self.assertEqual(corner["power_basis"], {
                    "activity_source": "global", "activity": block["activity"],
                    "duty": block["duty"], "parasitics": "spef_annotated"})

    def test_the_activity_pair_does_not_move_timing(self):
        spef_sta = json.loads(rp.SPEF_STA.read_text())
        timing = ("worst_slack_ns", "worst_hold_slack_ns", "fmax_mhz", "setup_violation_count",
                  "hold_violation_count", "total_negative_slack_ns")
        for anchor, report in self.reports.items():
            base = {c["corner"]: c for c in spef_sta["corners"]}
            for corner in report["corners"]:
                for field in timing:
                    self.assertEqual(corner[field], base[corner["corner"]][field],
                                     (anchor, corner["corner"], field))

    def test_power_is_positive_and_the_worst_is_the_largest_matrix_entry(self):
        matrix = self.power["matrix_mw"]
        entries = [v for row in matrix.values() for v in row.values()]
        self.assertEqual(len(entries), 70)
        self.assertTrue(all(v > 0 for v in entries))
        worst = self.power["summary"]["worst_mw"]
        self.assertEqual(worst["value"], max(entries))
        self.assertEqual(matrix[worst["liberty_corner"]][worst["vector"]], worst["value"])

    def test_the_activity_record_binds_its_report_and_the_bench_passed(self):
        self.assertEqual(self.activity["bench"]["report_sha256"], rp.sha256(rp.ACTIVITY_REPORT))
        self.assertEqual(len(self.activity["anchors"]), 7)
        self.assertEqual(len(self.activity["nets"]), len(self.activity["widths"]))
        for anchor, block in self.activity["anchors"].items():
            self.assertEqual((block["clocks"], block["strobes"], block["mismatches"], block["xwords"],
                              block["unknown_events"]), (4096, 64, 0, 0, 0), anchor)
            self.assertEqual(len(block["toggles_per_net"]), len(self.activity["nets"]))
            self.assertAlmostEqual(sum(block["toggles_per_net"]), block["toggles"])
            self.assertEqual(block["activity"], block["toggles"] / (block["bits"] * block["clocks"]))
            self.assertTrue(0 < block["activity"] < 1 and 0 < block["duty"] < 1)

    def test_the_summary_counts(self):
        summary = self.power["summary"]
        self.assertEqual((summary["points"], summary["reported"], summary["miss"]), (45, 10, 35))
        self.assertEqual(summary["reported_with_own_vector"], 5)


class Gates(unittest.TestCase):
    def setUp(self):
        self.activity, self.power, self.reports, self.shas = committed()
        self.spef = rp.sha256(rp.SPEF)

    def refused(self):
        self.assertTrue(rp.record_problems(self.power, self.activity, self.reports, self.spef,
                                           self.shas))

    def test_a_dropped_point(self):
        self.power["points"].pop()
        self.refused()

    def test_a_moved_miss_count(self):
        self.power["summary"]["miss"] = 34
        self.refused()

    def test_a_foreign_activity_basis(self):
        self.reports["tt-1.800V-27C"]["corners"][0]["power_basis"]["activity_source"] = "engine_default"
        self.refused()

    def test_another_spef(self):
        self.reports["tt-1.800V-27C"]["spef_content_hash"] = "sha256:" + "0" * 64
        self.refused()

    def test_an_incomplete_annotation(self):
        self.reports["tt-1.800V-27C"]["corners"][3]["spef_annotation"]["annotation_complete"] = False
        self.refused()

    def test_an_unconstrained_corner(self):
        self.reports["ff-1.980V-125C"]["corners"][2]["timing_status"] = "unconstrained"
        self.refused()

    def test_a_failed_bench_row(self):
        self.activity["anchors"]["sf-1.800V-27C"]["mismatches"] = 1
        self.refused()

    def test_a_report_that_is_not_the_committed_bytes(self):
        self.shas["ss-1.620V-125C"] = "0" * 64
        self.refused()

    def test_a_record_that_omits_a_vector(self):
        self.power["vectors"].pop()
        self.refused()

    def test_a_stand_in_map_that_left_the_declared_set(self):
        self.power["liberty_corners"] = self.power["liberty_corners"][:-1]
        self.refused()


class Prose(unittest.TestCase):
    """The README's and DR-016's figures, read against the committed records."""

    @classmethod
    def setUpClass(cls):
        cls.power = json.loads(rp.POWER_RECORD.read_text())
        cls.activity = json.loads(rp.ACTIVITY_RECORD.read_text())
        cls.sta = json.loads(rp.SPEF_STA.read_text())

    def span(self, values, digits):
        return f"{min(values):.{digits}f} – {max(values):.{digits}f}"

    def test_the_readme_s_ranges_are_the_record_s(self):
        text = (HERE / "README.md").read_text()
        vectors = self.power["vectors"]
        anchors = list(self.activity["anchors"].values())
        for quoted in (self.span([v["activity"] for v in vectors], 4),
                       self.span([v["duty"] for v in vectors], 4),
                       self.span([a["toggles_per_clock"] for a in anchors], 0),
                       self.span([v for row in self.power["matrix_mw"].values() for v in row.values()], 4)
                       + " mW"):
            self.assertIn(quoted, text)
        self.assertIn("45 – 50 % higher", text)
        tt = self.activity["anchors"]["tt-1.800V-27C"]
        clock = sum(t for t, w in zip(tt["toggles_per_net"], self.activity["widths"]) if t >= 1.9 * 4096 * w)
        hist = tt["activity_histogram_bits"]
        self.assertIn(f"{round(100 * clock / tt['toggles'])} % of the toggles", text)
        self.assertIn(f"{hist['0'] + hist['0.0']} bits toggle less than once in", text)
        self.assertIn(f"({hist['0']} of them never)", text)
        self.assertIn(f"{tt['nets']} variables, {tt['bits']} bits", text)
        self.assertIn(f"{self.activity['trace']['design_nets']} nets except the "
                      f"{len(self.activity['trace']['untraced_nets'])} that declare no connection", text)

    def test_the_readme_s_table_is_the_record(self):
        text = (HERE / "README.md").read_text()
        default = {c["corner"]: c["estimated_power_mw"] for c in self.sta["corners"]}
        for corner, row in self.power["matrix_mw"].items():
            own = [p for p in self.power["points"] if p["liberty_corner"] == corner and p["vector_match"]]
            cells = [f"`{corner}`", self.power["stand_in_map"][corner]]
            cells.append(f"{own[0]['p_dig_mw']:.4f} (`{own[0]['vector']}`)" if own else "—")
            cells += [self.span(row.values(), 4), f"{default[corner]:.4f}"]
            self.assertIn("| " + " | ".join(cells) + " |", text, corner)

    def test_the_lift_over_the_default_activity(self):
        default = {c["corner"]: c["estimated_power_mw"] for c in self.sta["corners"]}
        lift = [100 * (v / default[c] - 1) for c, row in self.power["matrix_mw"].items() for v in row.values()]
        self.assertEqual((round(min(lift)), round(max(lift))), (45, 50))

    def test_the_characterization_s_figures_are_the_record_s(self):
        text = " ".join((REPO / "measurements/characterization.md").read_text().split())
        vectors = self.power["vectors"]
        matrix = [v for row in self.power["matrix_mw"].values() for v in row.values()]
        self.assertTrue(f"{min(matrix):.4f}-{max(matrix):.4f} mW" in text, "P_dig range")
        row13 = next(line for line in (REPO / "measurements/characterization.md").read_text().splitlines()
                     if line.startswith("| 13 |"))
        self.assertIn(f"{min(matrix):.4f}-{max(matrix):.4f} mW", row13)
        own = self.power["matrix_mw"]["ss_n40C_1v60"]["ss-1.620V-m40C"]
        self.assertIn(f"own vector is {own:.4f} mW", row13)
        self.assertIn("DR-016-corrigendum-02.md", row13)
        self.assertTrue(f"{min(v['activity'] for v in vectors):.4f}-{max(v['activity'] for v in vectors):.4f}"
                        in text, "activity range")
        self.assertTrue(f"{min(v['duty'] for v in vectors):.4f}-{max(v['duty'] for v in vectors):.4f}"
                        in text, "duty range")
        default = {c["corner"]: c["estimated_power_mw"] for c in self.sta["corners"]}
        lift = [100 * (v / default[c] - 1) for c, row in self.power["matrix_mw"].items() for v in row.values()]
        self.assertTrue(f"{round(min(lift))}-{round(max(lift))} % higher than the engine's built-in default" in text,
                        "lift over the default activity")
        self.assertNotIn("45-49 % lower", text)
        self.assertTrue(f"{self.activity['anchors']['tt-1.800V-27C']['bits']} traced bits" in text)
        self.assertIn("`layout/digital/power/power-decimator.json`", text)
        self.assertIn("`spec/decisions/DR-016-decimator-power-corner-set.md`", text)
        self.assertNotIn("Power at each of the 45 corners", text)

    def test_dr015_s_figures_are_the_record_s(self):
        dr = (REPO / "spec/decisions/DR-016-corrigendum-02.md").read_text()
        vectors = self.power["vectors"]
        nominal = next(p for p in self.power["points"] if p["id"] == "tt/27C/1.80V")
        default = {c["corner"]: c["estimated_power_mw"] for c in self.sta["corners"]}
        self.assertTrue(f"{default['tt_025C_1v80']:.4f} mW" in dr, "default-activity figure")
        self.assertTrue(f"{nominal['p_dig_mw']:.4f} mW" in dr, "measured-activity figure")
        self.assertTrue(self.span([v["activity"] for v in vectors], 4).replace(" ", "") in dr, "activity")
        self.assertTrue(self.span([v["duty"] for v in vectors], 4).replace(" ", "") in dr, "duty")
        self.assertEqual((nominal["id"], nominal["liberty_corner"], nominal["vector_match"]),
                         ("tt/27C/1.80V", "tt_025C_1v80", True))
        spread = max(v["activity"] for v in vectors) / min(v["activity"] for v in vectors) - 1
        self.assertLess(spread, 0.004)
        worst_spread = max(max(r.values()) / min(r.values()) - 1 for r in self.power["matrix_mw"].values())
        self.assertLess(worst_spread, 0.002)


class BenchLog(unittest.TestCase):
    def test_an_anchor_without_its_summary_row_is_not_a_row(self):
        self.assertEqual(rp.bench_log("POWER_BENCH anchor=0 window_start=5\n"), [
            {"window_start": 5}])


if __name__ == "__main__":
    unittest.main()
