"""Tests for the parasitic-annotated STA's evidence and its gates. Run:
python3 -I -m unittest discover -s layout/digital -p 'test_*.py'

No klt, no OpenROAD, no PDK: the inputs are the committed SPEF, the committed
reports and mutated copies of them, so a gate that cannot fail is what these
tests would find. What is pinned:

- the committed extract report, SPEF and STA report admit (the engine-backed
  halves of --check, the re-hash and the re-grade, are the driver's job);
- each gate refuses one mutated copy: another producer, another PDK, a
  drifted engine, another layout or DEF, a parasitic finding, an unparseable
  pin, a reordered corner set, another SPEF, an incomplete annotation, a
  reader warning, an unconstrained corner, LEF-only parasitics;
- the SPEF binds to the report and to the DEF: its ports are the DEF's pins
  and its nets are the report's named parasitic nets;
- the request is the STA of record plus `spef`, and the reports differ in
  parasitics alone: the same corners, the same DEF;
- scrub removes exactly the one producing-checkout path and refuses anything
  else absolute;
- the deltas have the signs the model predicts: extracted wire costs setup
  and Fmax, and the propagated clock's extracted RC earns hold, at every
  corner.
"""
import gzip
import json
import pathlib
import re
import sys
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import run_spef as rs  # noqa: E402


def committed():
    extract = json.loads(gzip.decompress(rs.EXTRACT_REPORT.read_bytes()))
    sta = json.loads(rs.STA_REPORT.read_text())
    return extract, sta


class CommittedEvidence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.extract, cls.sta = committed()
        cls.spef = rs.SPEF.read_text()
        cls.sha = rs.sha256(rs.SPEF)

    def test_admits(self):
        self.assertEqual(rs.extract_problems(self.extract), [])
        self.assertEqual(rs.sta_problems(self.sta, self.sha), [])
        self.assertEqual(rs.spef_problems(self.spef, self.extract), [])

    def test_the_spef_is_the_one_both_reports_name(self):
        self.assertEqual(self.sta["spef_content_hash"], f"sha256:{self.sha}")
        self.assertEqual(self.sta["spef_path"], {"path": "layout/digital/decimator.spef", "scope": "repo"})
        self.assertEqual(self.extract["spef_path"], "layout/digital/decimator.spef")
        self.assertIn('*PROGRAM "klt extract"', self.spef.splitlines())
        self.assertIn('*VERSION "0.10.0"', self.spef.splitlines())
        self.assertIn('*DATE "Thu Jan 01 00:00:00 1970"', self.spef.splitlines())
        self.assertNotIn("/home/", self.spef)

    def test_the_spef_s_ports_are_the_def_s_pins_and_its_nets_the_report_s(self):
        self.assertEqual(rs.def_pins(rs.DEF.read_text()), sorted(self.extract["def_pins"]))
        named = [n for n in (e["net"] for e in self.extract["parasitics"]["nets"])
                 if not n.startswith("\\$")]
        self.assertEqual(len(re.findall(r"^\*D_NET ", self.spef, re.M)), len(named))
        self.assertEqual(len(named), 5371)
        self.assertEqual(self.extract["parasitics"]["c_count"], 5469)

    def test_the_extract_ran_on_the_committed_layout_under_the_tested_engine(self):
        provenance = self.extract["provenance"]
        self.assertEqual(provenance["input"]["content_hash"], f"sha256:{rs.sha256(rs.GDS)}")
        self.assertEqual(provenance["klt_version"], rs.KLT_PIN)
        self.assertEqual(provenance["pdk"]["version"], rs.PDK_PIN["sources_stamp"])
        self.assertIs(provenance["klayout_version_mismatch"], False)
        self.assertEqual(provenance["klayout_version"], "0.30.13")
        self.assertEqual(provenance["deck"]["name"], "sky130")

    def test_the_sta_ran_on_the_committed_def_and_annotates_every_net(self):
        self.assertEqual(self.sta["provenance"]["input"]["content_hash"], f"sha256:{rs.sha256(rs.DEF)}")
        self.assertEqual(len(self.sta["corners"]), 10)
        for corner in self.sta["corners"]:
            annotation = corner["spef_annotation"]
            self.assertEqual((annotation["design_nets_annotated"], annotation["design_nets_total"]),
                             (5371, 5371), corner["corner"])
            self.assertEqual(annotation["reader_warning_count"], 0)
            self.assertEqual(annotation["floating_driver_count"], 98)
            self.assertEqual(corner["setup_violation_count"] + corner["hold_violation_count"], 0)
            self.assertEqual(corner["total_negative_slack_ns"], 0)
            self.assertGreaterEqual(corner["worst_slack_ns"], 0)
            self.assertGreater(corner["worst_hold_slack_ns"], 0)

    def test_the_request_is_the_sta_of_record_plus_the_spef(self):
        request = json.loads(rs.STA_REQUEST.read_text())
        record = json.loads((HERE / "sta_request.json").read_text())
        self.assertEqual({k: v for k, v in request.items() if k != "spef"}, record)
        self.assertEqual(request["spef"], "decimator.spef")

    def test_the_two_reports_share_the_corners_and_the_def(self):
        record = json.loads((HERE / "sta-decimator.report.json").read_text())
        self.assertEqual([c["corner"] for c in record["corners"]],
                         [c["corner"] for c in self.sta["corners"]])
        self.assertEqual(record["provenance"]["input"], self.sta["provenance"]["input"])
        self.assertEqual(self.sta["engine_version"], record["engine_version"])

    def test_the_deltas_have_the_predicted_signs_at_every_corner(self):
        record = json.loads((HERE / "sta-decimator.report.json").read_text())
        rows = rs.timing_deltas(record, self.sta)
        self.assertEqual(len(rows), 10)
        for row in rows:
            with self.subTest(row["corner"]):
                self.assertLess(row["setup_delta_ns"], 0)
                self.assertGreater(row["hold_delta_ns"], 0)
                self.assertLess(row["fmax_delta_mhz"], 0)
                self.assertGreater(row["power_delta_pct"], 0)
        worst = min(rows, key=lambda r: r["setup_slack_ns"])
        self.assertEqual(worst["corner"], "ss_n40C_1v60")
        self.assertEqual(worst["setup_slack_ns"], 157.690)
        hold = min(rows, key=lambda r: r["hold_slack_ns"])
        self.assertEqual(hold["corner"], "ff_n40C_1v95")
        self.assertEqual(min(r["fmax_mhz"] for r in rows), 26.5801)
        self.assertEqual(max(r["fmax_mhz"] for r in rows), 107.787)

    def test_timing_deltas_on_a_synthetic_pair(self):
        base = {"corners": [{"corner": "c", "worst_slack_ns": 10.0, "worst_hold_slack_ns": 0.5,
                             "fmax_mhz": 100.0, "estimated_power_mw": 0.4}]}
        spef = {"corners": [{"corner": "c", "worst_slack_ns": 9.5, "worst_hold_slack_ns": 0.55,
                             "fmax_mhz": 90.0, "estimated_power_mw": 0.44,
                             "clock_propagation": {"max_network_latency_ns": 0.7}}]}
        row = rs.timing_deltas(base, spef)[0]
        self.assertEqual((row["setup_delta_ns"], row["hold_delta_ns"], row["fmax_delta_mhz"],
                          row["power_delta_pct"], row["clock_latency_ns"]),
                         (-0.5, 0.05, -10.0, 10.0, 0.7))
        self.assertEqual(row["fmax_loss_pct"], 10.0)


class ExtractGates(unittest.TestCase):
    def setUp(self):
        self.report, _ = committed()

    def refused(self):
        self.assertTrue(rs.extract_problems(self.report))

    def test_another_producer(self):
        self.report["provenance"]["klt_version"] = "0.9.2"
        self.refused()

    def test_another_pdk(self):
        self.report["provenance"]["pdk"]["version"] = "open_pdks 0000"
        self.refused()

    def test_a_drifted_engine(self):
        self.report["provenance"]["klayout_version_mismatch"] = True
        self.refused()

    def test_another_layout(self):
        self.report["provenance"]["input"]["content_hash"] = "sha256:" + "0" * 64
        self.refused()

    def test_a_parasitic_finding(self):
        self.report["parasitics"]["integrity"]["nets_with_findings"] = 1
        self.refused()

    def test_a_pin_that_did_not_promote_cleanly(self):
        self.report["def_pin_promotion"]["findings"] = ["x"]
        self.refused()

    def test_a_status_that_is_not_extracted(self):
        self.report["status"] = "error"
        self.refused()

    def test_the_full_report_shape(self):
        del self.report["parasitics"]["report_shape"]
        self.refused()


class StaGates(unittest.TestCase):
    def setUp(self):
        _, self.report = committed()
        self.sha = rs.sha256(rs.SPEF)

    def refused(self):
        self.assertTrue(rs.sta_problems(self.report, self.sha))

    def test_a_reordered_corner_set(self):
        self.report["corners"].reverse()
        self.refused()

    def test_another_spef(self):
        self.assertTrue(rs.sta_problems(self.report, "0" * 64))

    def test_another_def(self):
        self.report["provenance"]["input"]["content_hash"] = "sha256:" + "0" * 64
        self.refused()

    def test_an_incomplete_annotation(self):
        self.report["corners"][0]["spef_annotation"]["annotation_complete"] = False
        self.refused()

    def test_a_reader_warning(self):
        self.report["corners"][1]["spef_annotation"]["reader_warning_count"] = 3
        self.refused()

    def test_an_unconstrained_corner(self):
        self.report["corners"][2]["timing_status"] = "unconstrained"
        self.refused()

    def test_lef_only_parasitics(self):
        self.report["corners"][3]["power_basis"]["parasitics"] = "estimate_only"
        self.refused()

    def test_electrical_checks_not_against_the_spef(self):
        self.report["corners"][4]["electrical_checks"]["parasitics_source"] = "none"
        self.refused()

    def test_electrical_coverage_must_be_checked(self):
        corner = self.report["corners"][0]
        corner["electrical_checks"]["max_transition"]["coverage"] = "unsupported"
        del corner["electrical_checks"]["max_capacitance"]
        problems = rs.sta_problems(self.report, self.sha)
        for check in ("max_transition", "max_capacitance"):
            self.assertIn(f"{corner['corner']}: {check} coverage is not checked", problems)


class SpefGates(unittest.TestCase):
    def setUp(self):
        self.report, _ = committed()
        self.text = rs.SPEF.read_text()

    def test_a_port_that_is_not_a_def_pin(self):
        self.assertTrue(rs.spef_problems(self.text.replace("*PORTS\nVDDD B", "*PORTS\nVDDX B"),
                                         self.report))

    def test_a_net_count_that_is_not_the_report_s(self):
        cut = re.sub(r"^\*D_NET VDDD .*?\*END\n", "", self.text, count=1, flags=re.M | re.S)
        self.assertTrue(rs.spef_problems(cut, self.report))

    def test_an_anonymous_net(self):
        self.assertTrue(rs.spef_problems(self.text + "*D_NET $7 1.0\n*END\n", self.report))


class Scrub(unittest.TestCase):
    def test_the_one_producing_path_becomes_repo_relative(self):
        root = rs.REPO.resolve()
        report = {"spef_path": f"{root}/layout/digital/decimator.spef"}
        text = rs.scrub(json.dumps(report))
        self.assertEqual(json.loads(text)["spef_path"], "layout/digital/decimator.spef")
        self.assertNotIn(str(root), text)

    def test_no_producing_path_is_refused(self):
        with self.assertRaises(ValueError):
            rs.scrub(json.dumps({"spef_path": "layout/digital/decimator.spef"}))

    def test_two_producing_paths_are_refused(self):
        root = rs.REPO.resolve()
        with self.assertRaises(ValueError):
            rs.scrub(json.dumps({"spef_path": f"{root}/layout/digital/decimator.spef",
                                 "x": f"{root}/y"}))

    def test_a_home_path_elsewhere_is_refused(self):
        root = rs.REPO.resolve()
        with self.assertRaises(ValueError):
            rs.scrub(json.dumps({"spef_path": f"{root}/layout/digital/decimator.spef",
                                 "x": "/home/someone/else"}))


class Prose(unittest.TestCase):
    """layout/README.md's parasitic-annotated STA figures, read against the records."""

    @classmethod
    def setUpClass(cls):
        cls.extract, cls.sta = committed()
        cls.record = json.loads((HERE / "sta-decimator.report.json").read_text())
        cls.readme = " ".join((HERE.parent / "README.md").read_text().split())

    def quoted(self, text):
        self.assertTrue(text in self.readme, text)

    def test_the_headline_figures(self):
        rows = rs.timing_deltas(self.record, self.sta)
        worst = min(rows, key=lambda r: r["setup_slack_ns"])
        hold = min(rows, key=lambda r: r["hold_slack_ns"])
        self.quoted(f"{worst['setup_slack_ns']:.3f} ns")
        self.quoted(f"Fmax {min(r['fmax_mhz'] for r in rows):.2f} MHz")
        self.quoted(f"{hold['hold_slack_ns']:.5f} ns")
        self.quoted(f"Fmax {max(r['fmax_mhz'] for r in rows):.2f} MHz")
        self.quoted(f"{-max(r['setup_delta_ns'] for r in rows):.3f}–{-min(r['setup_delta_ns'] for r in rows):.3f} ns")
        self.quoted(f"{min(r['hold_delta_ns'] for r in rows):.4f}–{max(r['hold_delta_ns'] for r in rows):.4f} ns")
        latencies = [r["clock_latency_ns"] for r in rows]
        self.quoted(f"{min(latencies):.3f}–{max(latencies):.3f} ns")
        fmax_drop = [r["fmax_loss_pct"] for r in rows]
        self.quoted(f"{min(fmax_drop):.2f}–{max(fmax_drop):.2f} %")
        margin = min(r["fmax_mhz"] for r in rows) / 5.12
        self.assertEqual(round(margin, 1), 5.2)
        self.quoted(f"{margin:.1f}x frequency margin")

    def test_the_per_corner_table_is_the_record(self):
        base = {c["corner"]: c for c in self.record["corners"]}
        for r in rs.timing_deltas(self.record, self.sta):
            old = base[r["corner"]]
            row = (f"| `{r['corner']}` | {old['worst_slack_ns']:.3f} | {r['setup_slack_ns']:.3f} | "
                   f"−{-r['setup_delta_ns']:.3f} | {old['worst_hold_slack_ns']:.5f} | {r['hold_slack_ns']:.5f} | "
                   f"+{r['hold_delta_ns']:.5f} | {old['fmax_mhz']:.2f} | {r['fmax_mhz']:.2f} |")
            self.quoted(row)

    def test_the_extraction_figures(self):
        parasitics = self.extract["parasitics"]
        self.quoted(f"{parasitics['r_count']} nets carry parasitics")
        cc = parasitics["cc_count"]
        self.quoted(f"Coupling is {cc // 1000} {cc % 1000:03d} capacitors "
                    f"({parasitics['total_coupling_capacitance_ff']:.1f} fF")
        self.quoted(f"{parasitics['total_capacitance_ff'] / 1000:.2f} pF to ground")
        self.quoted(f"sha256 `{rs.sha256(rs.SPEF)[:8]}…{rs.sha256(rs.SPEF)[-8:]}`")

    def test_the_annotation_figures(self):
        annotation = self.sta["corners"][0]["spef_annotation"]
        self.quoted(f"`design_nets_annotated` {annotation['design_nets_annotated']} of")
        self.quoted(f"`design_nets_total` {annotation['design_nets_total']}")
        self.quoted(f"The {annotation['floating_driver_count']} `floating_driver`s")

    def test_the_electrical_rule_figures(self):
        """DR-020's #588 repair: no corner of this route breaks either library limit."""
        corners = {c["corner"]: c["electrical_checks"] for c in self.sta["corners"]}
        self.assertEqual(len(corners), 10)
        for check in ("max_transition", "max_capacitance"):
            self.assertEqual({e[check]["coverage"] for e in corners.values()}, {"checked"}, check)
            self.assertEqual({c: e[check]["violation_count"] for c, e in corners.items()},
                             dict.fromkeys(corners, 0), check)
        cap = corners["ss_n40C_1v60"]["max_capacitance"]
        self.quoted(f"{cap['violation_count']} nets at `ss_n40C_1v60` (worst excess none)")


class CharacterizationProse(unittest.TestCase):
    """measurements/characterization.md's parasitic-annotated figures, against the records."""

    def test_the_figures_are_the_record_s(self):
        text = " ".join((rs.REPO / "measurements/characterization.md").read_text().split())
        _, sta = committed()
        record = json.loads((HERE / "sta-decimator.report.json").read_text())
        rows = rs.timing_deltas(record, sta)
        worst = min(rows, key=lambda r: r["setup_slack_ns"])
        hold = min(rows, key=lambda r: r["hold_slack_ns"])
        for quoted in (f"{worst['setup_slack_ns']:.3f} ns at `ss_n40C_1v60` (Fmax "
                       f"{worst['fmax_mhz']:.2f} MHz)",
                       f"{hold['hold_slack_ns']:.5f} ns at `ff_n40C_1v95`",
                       f"Fmax {max(r['fmax_mhz'] for r in rows):.2f} MHz",
                       f"{-max(r['setup_delta_ns'] for r in rows):.3f}-{-(min(r['setup_delta_ns'] for r in rows)):.3f} ns",
                       f"{min(r['hold_delta_ns'] for r in rows):.4f}-{max(r['hold_delta_ns'] for r in rows):.4f} ns"):
            self.assertTrue(quoted in text, quoted)
        loss = [r["fmax_loss_pct"] for r in rows]
        self.assertIn(f"{min(loss):.2f}-{max(loss):.2f} % of Fmax", text)
        annotation = sta["corners"][0]["spef_annotation"]
        self.assertTrue(f"{annotation['design_nets_annotated']} of {annotation['design_nets_total']} timed nets"
                        in text)
        cap = {c["corner"]: c["electrical_checks"] for c in sta["corners"]}
        self.assertTrue(f"{cap['ss_n40C_1v60']['max_capacitance']['violation_count']} net over its max-capacitance limit"
                        in text)
        self.assertIn("`layout/digital/sta-spef-decimator.report.json`", text)


class DefPins(unittest.TestCase):
    def test_the_pins_section_alone(self):
        text = ("PINS 2 ;\n- VDDD + NET VDDD + SPECIAL\n ;\n- dout[3] + NET dout[3]\n ;\n"
                "END PINS\nNETS 1 ;\n- a ( PIN X ) + ROUTED\nEND NETS\n")
        self.assertEqual(rs.def_pins(text), ["VDDD", "dout[3]"])


if __name__ == "__main__":
    unittest.main()
