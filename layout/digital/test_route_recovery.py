"""Regression gates for the #588 recovery from the completed route artifacts."""
import copy
import hashlib
import importlib.metadata
import json
import pathlib
import re
import subprocess
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import recover_pnr_power as power
import run_slew_baseline as slew
import run_spef as rs

MANIFEST = rs.REPO / "manifests/sky130-sigma-delta-adc.json"
VERDICT = rs.REPO / "manifests/sky130-sigma-delta-adc.signoff.json"


def load(path):
    return json.loads(path.read_text())


def git_baseline(name):
    return subprocess.check_output(["git", "show", f"{slew.BASE}:layout/digital/{name}"], cwd=rs.REPO)


class PowerRecovery(unittest.TestCase):
    def setUp(self):
        self.sweep = load(power.SWEEP)
        self.report = load(power.REPORT)

    def test_current_route_and_power_receipt_are_bound(self):
        power.verify_route(self.sweep)
        self.assertEqual(self.report["evidence_method"], "recovered_route_power_audit")
        self.assertEqual(self.report["status"], "ok")
        self.assertEqual(self.report["stage_reached"], "route")
        self.assertEqual(self.report["content_sha256"], self.sweep["content_sha256"])
        self.assertEqual(self.report["route_receipt"], {"file": power.SWEEP.name, "sha256": rs.sha256(power.SWEEP)})
        self.assertEqual(self.report["route_openroad_version"], self.sweep["openroad_version"])
        self.assertEqual(self.report["def_merge"], {"status": "ok", "gds_sha256": rs.sha256(rs.GDS),
                                                   "def_content_hash": f"sha256:{rs.sha256(rs.DEF)}"})
        self.assertEqual(rs.producer_problems(self.report), [])
        self.assertEqual(self.report["provenance"]["input"]["content_hash"], f"sha256:{rs.sha256(rs.GDS)}")
        placed = self.report["power"]["placed"]
        self.assertEqual((placed["status"], placed["missing"]), ("complete", []))
        self.assertTrue(self.report["power"]["pdn"])
        self.assertGreater(placed["tapcells"], 0)
        self.assertGreater(placed["fillers"], 0)
        manifest = load(MANIFEST)
        self.assertIn({"file": f"layout/digital/{power.REPORT.name}",
                       "content_hash": f"sha256:{rs.sha256(rs.GDS)}"}, manifest["evidence"]["11.digital"])
        verdict = next(item for item in load(VERDICT)["items"] if item["id"] == 11 and item["partition"] == "digital")
        self.assertEqual(verdict["status"], "met")

    def test_changed_route_inputs_cannot_be_used(self):
        for name in power.ARTIFACTS:
            with self.subTest(name=name):
                changed = copy.deepcopy(self.sweep)
                changed["content_sha256"][name] = "0" * 64
                with self.assertRaisesRegex(ValueError, name):
                    power.verify_route(changed)

    def test_klt_def_audit_reproduces_counts_and_refuses_missing_taps(self):
        try:
            version = importlib.metadata.version("klayout-tools")
        except importlib.metadata.PackageNotFoundError:
            version = None
        if version != rs.KLT_PIN:
            self.skipTest("the pinned klt Python package is installed by the signoff CI job")
        request = load(power.REQUEST)
        actual = power.measured_power(request, rs.DEF)
        self.assertEqual(actual, self.report["power"])
        with tempfile.TemporaryDirectory() as td:
            damaged = pathlib.Path(td) / "missing-taps.def"
            damaged.write_text(rs.DEF.read_text().replace(actual["tapcell_master"], "absent_tap_master"))
            with self.assertRaisesRegex(ValueError, "incomplete DEF power-delivery audit"):
                power.measured_power(request, damaged)


class SlewBaseline(unittest.TestCase):
    def test_negative_control_preserves_original_violations(self):
        report = load(slew.REPORT)
        self.assertEqual(report["baseline_commit"], slew.BASE)
        self.assertEqual(report["klt_version"], rs.KLT_PIN)
        self.assertEqual(report["pdk_sources_stamp"], rs.PDK_PIN["sources_stamp"])
        for name in slew.FILES:
            self.assertEqual(report["content_sha256"][name], hashlib.sha256(git_baseline(name)).hexdigest())
        self.assertEqual(json.loads(git_baseline("sta_spef_request.json")), load(rs.STA_REQUEST))
        historical = json.loads(git_baseline("sta-spef-decimator.report.json"))
        for corner in historical["corners"]:
            expected = {"max_transition": 0, "max_capacitance": 0, "setup": 0, "hold": 0}
            if corner["corner"] == slew.SS:
                expected.update(max_transition=11, max_capacitance=1)
            self.assertEqual(report["negative_control"][corner["corner"]], expected)
            self.assertEqual(corner["electrical_checks"]["max_transition"]["violation_count"], expected["max_transition"])
            self.assertEqual(corner["electrical_checks"]["max_capacitance"]["violation_count"], expected["max_capacitance"])
        self.assertEqual(set(report["negative_control"]), set(load(rs.STA_REQUEST)["pdk"]["corners"]))

    def test_slew_pairs_and_distinct_affected_nets(self):
        report = load(slew.REPORT)
        pairs = report["qualifying_observations"]
        self.assertEqual(len(pairs), len({tuple(row[:3]) for row in pairs}))
        self.assertTrue(all(row[2] in ("rise", "fall") and row[3] > slew.THRESHOLD for row in pairs))
        self.assertEqual(slew.summarize(pairs), report["summary"])
        connected = re.findall(r"\.(?:Y|X|Q)\s*\(\s*([^()]+)\s*\)",
                               git_baseline("decimator_pnr.v").decode())
        self.assertEqual(report["connected_driver_count"], len(connected))
        self.assertEqual(report["connected_driver_count"], 5302)
        self.assertEqual(report["paired_observation_count"], 2 * len(connected))
        self.assertEqual(report["summary"]["tt_over_0p5_net_count"], 41)
        self.assertIn(["_4583_/X", "_1153_", "rise", 0.738134, 1.603265], pairs)
        tt = {("a/X", "net", "rise"): 0.6, ("a/X", "net", "fall"): 0.55}
        ss = {("a/X", "net", "fall"): 1.1, ("a/X", "net", "rise"): 1.2}
        self.assertEqual(slew.summarize(slew.pair_observations(tt, ss))["tt_over_0p5_net_count"], 1)
        self.assertEqual(slew.summarize(slew.pair_observations(tt, ss))["ratio_max"], 2)
        with self.assertRaisesRegex(ValueError, "same driver pins and transitions"):
            slew.pair_observations(tt, {("a/X", "net", "rise"): 1.2})


class SdfEvidence(unittest.TestCase):
    def test_export_binds_to_current_routed_def_spef_and_sdf(self):
        request = load(HERE / "sta_sdf_request.json")
        expected = load(rs.STA_REQUEST)
        expected["pdk"]["corners"] = [load(power.REQUEST)["pdk"]["corner"]]
        expected["sdf"] = True
        self.assertEqual(request, expected)
        report = load(HERE / "sta-sdf-decimator.report.json")
        self.assertEqual(rs.sta_input_problems(report, expected["pdk"]["corners"], rs.sha256(rs.SPEF)), [])
        corner = report["corners"][0]
        self.assertTrue(corner["spef_annotation"]["annotation_complete"])
        self.assertTrue(corner["spef_annotation"]["delay_changed"])
        self.assertEqual(corner["spef_annotation"]["reader_warning_count"], 0)
        self.assertEqual((corner["setup_violation_count"], corner["hold_violation_count"]), (0, 0))
        for name in ("max_capacitance", "max_transition"):
            check = corner["electrical_checks"][name]
            self.assertEqual((check["coverage"], check["violation_count"]), ("checked", 0))
        self.assertEqual(corner["sdf"], {"path": "layout/digital/decimator.sdf", "scope": "repo",
                                         "content_hash": f"sha256:{rs.sha256(HERE / 'decimator.sdf')}"})

    def test_sdf_cell_types_match_current_gate_netlist(self):
        netlist = (HERE / "decimator_pnr.v").read_text()
        sdf = (HERE / "decimator.sdf").read_text()
        net_types = {name.lstrip("\\"): cell for cell, name in re.findall(r"^\s*(sky130_fd_sc_hd__\w+)\s+(\S+)\s*\(", netlist, re.M)}
        sdf_types = {name.replace("\\/", "/"): cell for cell, name in re.findall(r'\(CELLTYPE "(sky130_fd_sc_hd__\w+)"\)\s*\(INSTANCE (\S+)\)', sdf)}
        # The two antenna diode cells have no delay arcs and are omitted by write_sdf.
        self.assertEqual(sdf_types, {name: cell for name, cell in net_types.items() if not cell.endswith("__diode_2")})
        self.assertEqual(sdf_types["_4583_"], "sky130_fd_sc_hd__clkbuf_2")

    def test_functional_report_is_cited_and_bound_to_current_route(self):
        path = "verification/decimator/fv-sdf-decimator.report.json"
        report = load(rs.REPO / path)
        self.assertEqual((report["status"], report["passed_count"], report["test_count"]), ("pass", 8, 8))
        annotation = report["environment"]["sdf"]
        self.assertTrue(annotation["annotated"])
        self.assertTrue(annotation["partial"])
        self.assertEqual(annotation["entries"], "interconnect")
        self.assertEqual(report["environment"]["sources"][0]["sha256"], rs.sha256(HERE / "decimator_pnr.v"))
        self.assertEqual(report["provenance"]["sdf_sha256"], rs.sha256(HERE / "decimator.sdf"))

        # The recorded OpenSTA export writes one INTERCONNECT entry per line.
        sdf = (HERE / "decimator.sdf").read_text()
        interconnect = re.findall(r"^[ \t]*\(INTERCONNECT\b[^\n]*", sdf, re.M)
        self.assertEqual(len(interconnect), 14_167)
        self.assertEqual({entry.split(maxsplit=3)[-1].strip() for entry in interconnect},
                         {"(0.000:0.000:0.000))"})
        iopath_count = len(re.findall(r"^[ \t]*\(IOPATH\b", sdf, re.M))
        drops = annotation["dropped"]
        self.assertEqual(iopath_count, 14_933)
        self.assertEqual(drops["iopath_interconnect_only"]["count"], iopath_count)
        self.assertEqual(drops["timingcheck"]["count"], 924)
        self.assertEqual(drops["zero_delay_internal_bus_net_interconnect"]["count"], 2_785)

        self.assertEqual(load(MANIFEST)["evidence"]["7.digital"],
                         [{"file": path, "content_hash": report["provenance"]["input"]["content_hash"]}])
        verdict = next(item for item in load(VERDICT)["items"] if item["id"] == 7 and item["partition"] == "digital")
        self.assertEqual(verdict["status"], "met")

if __name__ == "__main__":
    unittest.main()
