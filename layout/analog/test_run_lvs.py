"""Tests for the analog partition's LVS evidence and its driver (issue #32). Run:

    python3 -I -m unittest discover -s layout/analog -p 'test_*.py'

``run_lvs.py`` compares ``layout/analog/modulator.gds`` against the T1 item-1
netlists (``klt lvs``, request ``lvs_request.json``) and commits the report
as the analog half of T1 item 4.  The compare itself is klt's, run when the
driver regenerates the report and again under ``--check``/``--rerun``.  What
this module pins, with no ``klt`` and no PDK, is what a silent drift would
corrupt:

- the reference is the item-1 netlists' own bytes, and those are the files a
  deck includes and the item-1 envelope attests;
- the request carries the options the negative controls show are load-bearing;
- the committed report is a warnings-only ``match`` whose layout, reference
  and deck hashes are the committed stream's, the reference's and the deck
  the partition's DRC evidence names, and whose compare covered every device
  by flavour and geometry;
- the manifest and the verdict of record cite that report for item 4, and
  the digital partition's LVS report is fresh against its own committed
  layout and netlist;
- the driver's gates, on fixtures;
- the scratch compare and the native check ``layout/top/run_lvs.py`` runs
  through this driver too (issue #575), with klt stubbed: the combine flake
  is retried until a verdict or the limit and no other inconclusive is,
  invalid JSON passes klt's stderr on, and drift stops ``--check`` and
  ``--rerun`` before klt is resolved.
"""
import contextlib
import hashlib
import io
import json
import pathlib
import re
import sys
import tempfile
import unittest
from unittest import mock

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(HERE))

from layout_test_common import Klt, load_generator  # noqa: E402

rl = load_generator("run_lvs.py")
REQUEST = json.loads((HERE / "lvs_request.json").read_text())
REPORT = json.loads((HERE / "lvs-modulator.report.json").read_text())
EXTRACT = json.loads((HERE / "extract-device-count.json").read_text())
DRC = json.loads((HERE / "drc.report.json").read_text())
DIGITAL = json.loads((REPO / "layout/digital/lvs-decimator.report.json").read_text())
MANIFEST = json.loads((REPO / "manifests/sky130-sigma-delta-adc.json").read_text())
VERDICT = json.loads((REPO / "manifests/sky130-sigma-delta-adc.signoff.json").read_text())
PIN = (REPO / ".github" / "klt-version").read_text().strip()
PORTS = ["vdda", "vssa", "vinp", "vinn", "vrefp", "vrefn", "vcm", "ibias", "clk", "bs"]

DISCLOSED_WARNINGS = {
    "device.geometry_not_compared": 2,
    "device.parameter_excluded": 3,
    "device.placeholder_value": 3,
    "topology": 1,
    "topology.flattened": 1,
    "topology.top_level_pins_anchored": 1,
}

COMPARED = {
    "nfet": ("nfet_01v8", ["L", "W"]),
    "nfet__lvt": ("nfet_01v8_lvt", ["L", "W"]),
    "pfet": ("pfet_01v8", ["L", "W"]),
    "pfet__lvt": ("pfet_01v8_lvt", ["L", "W"]),
    "res_high_po": ("res_high_po", ["L", "W"]),
    "res_xhigh_po": ("res_xhigh_po", ["L", "W"]),
    "sky130_fd_pr__model__cap_mim": ("cap_mim_m3_1", ["A", "P"]),
}

OPTIONS = {
    "combine_devices": True,
    "flatten_reference": True,
    "anchor_top_level_pins": True,
    "strict_top_level_pin_count": True,
    "supply_nets": ["vdda", "vssa"],
    "compare_mos_flavour": True,
    "compare_parameters": {
        "res_high_po": ["L", "W"],
        "res_xhigh_po": ["L", "W"],
        "sky130_fd_pr__model__cap_mim": ["A", "P"],
    },
}


def sha256_of(path):
    return hashlib.sha256(pathlib.Path(path).read_bytes()).hexdigest()


def verdict_row(item, partition):
    return next(i for i in VERDICT["items"]
                if i["id"] == item and i["partition"] == partition)


class TheReference(unittest.TestCase):
    def test_the_committed_reference_is_the_item1_netlists_one_after_another(self):
        committed = (HERE / "lvs_reference.spice").read_bytes()
        self.assertEqual(committed, rl.reference_bytes())
        self.assertTrue(committed.startswith(rl.REFERENCE_HEADER))
        body = committed[len(rl.REFERENCE_HEADER):]
        at = 0
        for name in rl.NETLISTS:
            bytes_ = (REPO / name).read_bytes()
            self.assertEqual(body.find(bytes_), at, name)
            at += len(bytes_)
        self.assertEqual(at, len(body))
        for line in rl.REFERENCE_HEADER.decode().splitlines():
            self.assertTrue(line.startswith("* "), line)

    def test_no_netlist_ends_mid_line(self):
        for path in rl.netlist_paths():
            self.assertTrue(path.read_bytes().endswith(b"\n"), path.name)

    def test_the_netlists_are_the_decks_include_list(self):
        bench = (REPO / "sim/modulator-tran/modulator_tran.cir").read_text()
        included = re.findall(r'^\.include "\.\./\.\./(design/[^"]+)"$', bench, re.M)
        self.assertEqual(list(rl.NETLISTS), included)

    def test_each_netlist_is_pinned_by_the_item1_envelope(self):
        envelope = json.loads((REPO / "design/attest/item1-analog-envelope.json").read_text())
        pins = {p["path"]["path"]: p["content_hash"]
                for p in envelope["provenance"]["input"]["paths"]}
        for name in rl.NETLISTS:
            self.assertEqual(pins.get(name), "sha256:" + sha256_of(REPO / name), name)

    def test_drift_names_a_stale_or_missing_reference(self):
        with tempfile.TemporaryDirectory() as scratch:
            netlists = []
            for n, text in enumerate(("M1 a b c d nfet\n", "M2 e f g d pfet\n")):
                path = pathlib.Path(scratch) / f"n{n}.spice"
                path.write_text(text)
                netlists.append(path)
            committed = pathlib.Path(scratch) / "ref.spice"
            self.assertEqual(rl.reference_drift(committed, netlists),
                             [f"{committed} does not exist"])
            committed.write_bytes(rl.reference_bytes(netlists))
            self.assertEqual(rl.reference_drift(committed, netlists), [])
            committed.write_bytes(rl.reference_bytes(netlists) + b"*.edited\n")
            self.assertTrue(rl.reference_drift(committed, netlists))
            committed.write_bytes(rl.reference_bytes(netlists))
            netlists[1].write_text("M2 e f g d nfet\n")
            self.assertTrue(rl.reference_drift(committed, netlists))


class TheRequest(unittest.TestCase):
    def test_the_layout_side_is_the_committed_stream_and_its_own_interface(self):
        layout = REQUEST["layout"]
        self.assertEqual((layout["file"], layout["deck"], layout["top"]),
                         ("modulator.gds", "sky130", "modulator"))
        self.assertEqual(layout["declared_pins"], PORTS)
        header = re.search(r"^\.subckt modulator (.+)$",
                           (REPO / "design/modulator/modulator.spice").read_text(), re.M)
        self.assertEqual(header.group(1).split(), layout["declared_pins"])
        self.assertTrue(layout["rename_declared_pins"])
        flags = EXTRACT["pin_promotion"]["flags"]
        self.assertEqual(layout["pin_source_cells"],
                         [f.split()[1] for f in flags if f.startswith("--pin-source-cells")])

    def test_the_reference_side_is_the_schematic_netlists_in_the_simulation_form(self):
        reference = REQUEST["reference"]
        self.assertEqual((reference["netlist"], reference["top"], reference["form"], reference["deck"]),
                         ("lvs_reference.spice", "modulator", "subckt-call", "sky130"))
        self.assertEqual(REQUEST["engine"], "klayout")

    def test_the_load_bearing_options_are_set(self):
        self.assertEqual(REQUEST["options"], OPTIONS)


class TheReport(unittest.TestCase):
    def test_the_verdict_is_a_warnings_only_match(self):
        self.assertEqual(rl.report_problems(REPORT), [])
        self.assertEqual(REPORT["error_count"], 0)
        self.assertTrue(REPORT["mismatches"])
        self.assertTrue(all(m["severity"] == "warning" for m in REPORT["mismatches"]))
        self.assertEqual(rl.warning_categories(REPORT), DISCLOSED_WARNINGS)
        self.assertEqual((REPORT["mismatch_count"], REPORT["mismatches_omitted"]),
                         (sum(DISCLOSED_WARNINGS.values()), False))

    def test_power_connectivity_is_not_asked_of_a_schematic_reference(self):
        power = REPORT["power_connectivity"]
        self.assertEqual(power["status"], "unchecked")
        self.assertIn("'subckt-call'", power["reason"])
        self.assertEqual((power["finding_count"], power["findings"]), (0, []))

    def test_the_report_pins_the_committed_stream_and_reference(self):
        stream = "sha256:" + sha256_of(HERE / "modulator.gds")
        self.assertEqual(REPORT["layout"], {"path": "layout/analog/modulator.gds", "scope": "repo"})
        self.assertEqual(REPORT["environment"]["layout_sha256"], stream[7:])
        self.assertEqual(REPORT["provenance"]["input"], {"content_hash": stream, "role": "layout"})
        self.assertEqual(REPORT["reference"],
                         {"path": "layout/analog/lvs_reference.spice", "scope": "repo"})
        self.assertEqual(REPORT["environment"]["reference_sha256"],
                         sha256_of(HERE / "lvs_reference.spice"))
        self.assertIsNone(REPORT["environment"]["extracted_netlist"])

    def test_the_build_is_the_pinned_klt_and_the_partitions_deck(self):
        prov = REPORT["provenance"]
        self.assertEqual(REPORT["engine"], "klayout")
        self.assertEqual((prov["klt_version"], prov["klt_reinstall_spec"]),
                         (PIN, f"klayout-tools=={PIN}"))
        self.assertEqual(prov["deck"]["name"], "sky130")
        self.assertEqual(prov["deck"]["content_hash"], DRC["provenance"]["deck"]["content_hash"])
        self.assertEqual(prov["deck"]["content_hash"], DIGITAL["provenance"]["deck"]["content_hash"])
        self.assertTrue(prov["deck"]["released"])

    def test_the_report_echoes_the_request(self):
        echo = REPORT["options"]
        for key, value in OPTIONS.items():
            self.assertEqual(echo[key], value if key != "supply_nets" else ["VDDA", "VSSA"], key)
        self.assertEqual(REPORT["declared_pins"], sorted(PORTS))
        self.assertEqual(REPORT["pin_source_cells"], REQUEST["layout"]["pin_source_cells"])
        self.assertTrue(REPORT["rename_declared_pins"])
        self.assertEqual(REPORT["top_level_pin_anchoring"],
                         {"enabled": True, "anchored_pin_count": len(PORTS)})
        self.assertEqual(REPORT["reference_conversion"],
                         {"form": "subckt-call", "deck": "sky130", "device_map": None})
        self.assertEqual((REPORT["top"], REPORT["reference_top"]), ("modulator", "MODULATOR"))

    def test_every_device_was_compared_by_flavour_and_geometry(self):
        coverage = {c["class"]: c for c in REPORT["device_parameter_coverage"]}
        self.assertEqual(set(coverage), set(COMPARED))
        for cls, (family, compared) in COMPARED.items():
            count = EXTRACT["netlist_combined_counts"][family]
            self.assertEqual(coverage[cls]["compared"], compared, cls)
            self.assertEqual((coverage[cls]["layout_devices"], coverage[cls]["reference_devices"]),
                             (count, count), cls)
        devices = sum(c["layout_devices"] for c in coverage.values())
        nets = EXTRACT["net_count"]
        self.assertEqual(REPORT["counts"],
                         {"nets": {"layout": nets["extracted"], "reference": nets["schematic"],
                                   "matched": nets["schematic"]},
                          "devices": {"layout": devices, "reference": devices, "matched": devices},
                          "pins": {"layout": len(PORTS), "reference": len(PORTS),
                                   "matched": len(PORTS)}})

    def test_every_port_is_paired_with_its_own_pin(self):
        rows = {(r["layout"], r["reference"]) for r in REPORT["net_correspondence"] if r["pin"]}
        self.assertEqual(rows, {(port, port.upper()) for port in PORTS})

    def test_the_report_names_no_host_path(self):
        text = (HERE / "lvs-modulator.report.json").read_text()
        for leak in ("/home/", "/tmp/", "/Users/", "analog/_gen/", ".loom/"):
            self.assertNotIn(leak, text)


class TheClaim(unittest.TestCase):
    def test_the_manifest_and_the_verdict_cite_the_report_for_item4(self):
        stream = "sha256:" + sha256_of(HERE / "modulator.gds")
        citation = {"file": "layout/analog/lvs-modulator.report.json", "content_hash": stream}
        self.assertEqual(MANIFEST["evidence"]["4.analog"], citation)
        self.assertEqual(MANIFEST["evidence"]["2.analog"]["content_hash"], stream)
        row = verdict_row(4, "analog")
        self.assertEqual((row["status"], row["reason"]), ("met", None))
        self.assertEqual({k: row["citation"][k] for k in ("file", "kind", "check_status",
                                                         "content_hash", "input_verified")},
                         {"file": citation["file"], "kind": "lvs", "check_status": "match",
                          "content_hash": stream, "input_verified": True})
        self.assertEqual(VERDICT["build"]["version"], PIN)

    def test_item4_reads_met_in_both_partitions(self):
        for partition in ("analog", "digital"):
            self.assertEqual(verdict_row(4, partition)["status"], "met", partition)
        met = sum(i["status"] == "met" for i in VERDICT["items"])
        self.assertEqual(VERDICT["t1_met_count"], met)
        self.assertNotIn(4, {i["id"] for i in VERDICT["items"] if i["status"] == "unmet"})


class TheDigitalReport(unittest.TestCase):
    def test_the_digital_report_is_a_match_with_power_connectivity(self):
        self.assertEqual(rl.report_problems(DIGITAL), [])
        self.assertEqual(DIGITAL["error_count"], 0)
        self.assertTrue(all(m["severity"] == "warning" for m in DIGITAL["mismatches"]))
        power = DIGITAL["power_connectivity"]
        self.assertEqual((power["status"], power["finding_count"], power["findings"]),
                         ("match", 0, []))
        instances = sum(c["instance_count"] for c in DIGITAL["abstracted_cells"])
        self.assertEqual(power["instance_count"], instances)
        self.assertGreater(instances, 0)
        self.assertEqual(power["expected_nets"], {"VGND": "VSSD", "VPWR": "VDDD"})
        self.assertEqual(DIGITAL["top_level_pin_anchoring"],
                         {"enabled": True,
                          "anchored_pin_count": DIGITAL["counts"]["pins"]["reference"]})

    def test_the_digital_report_is_fresh_against_its_layout_and_netlist(self):
        digital = REPO / "layout/digital"
        stream = "sha256:" + sha256_of(digital / "decimator.gds")
        env = DIGITAL["environment"]
        self.assertEqual(env["layout_sha256"], stream[7:])
        self.assertEqual(env["reference_sha256"], sha256_of(digital / "decimator_pnr.v"))
        self.assertEqual(DIGITAL["provenance"]["input"]["content_hash"], stream)
        self.assertEqual(DIGITAL["provenance"]["klt_version"], PIN)
        self.assertEqual(MANIFEST["evidence"]["4.digital"],
                         {"file": "layout/digital/lvs-decimator.report.json",
                          "content_hash": stream})


class TheDriver(unittest.TestCase):
    def test_report_problems_names_what_is_not_a_clean_match(self):
        faithful = {"status": "match", "error_count": 0,
                    "power_connectivity": {"status": "unchecked"}}
        self.assertEqual(rl.report_problems(faithful), [])
        self.assertEqual(rl.report_problems({"status": "mismatch", "error_count": 3,
                                             "power_connectivity": {"status": "match"}}),
                         ["status is 'mismatch'", "3 error-severity mismatch(es)"])
        self.assertEqual(rl.report_problems({"status": "match", "error_count": 0,
                                             "power_connectivity": {"status": "mismatch"}}),
                         ["power_connectivity.status is 'mismatch'"])
        self.assertEqual(rl.report_problems({}), ["status is None"])

    def test_a_control_rewrites_exactly_one_card(self):
        text = rl.reference_bytes().decode()
        for control in rl.CONTROLS:
            mutated = rl.mutated(text, control)
            if control.old:
                self.assertEqual(text.count(control.old), 1, control.name)
                self.assertNotEqual(control.old, control.new, control.name)
                self.assertEqual(mutated, text.replace(control.old, control.new))
                self.assertEqual(len(mutated), len(text) + len(control.new) - len(control.old))
            else:
                self.assertEqual(mutated, text)
            for key in control.options:
                self.assertIn(key, REQUEST["options"], control.name)
            self.assertIn(control.status, ("match", "mismatch"))
        with self.assertRaises(RuntimeError):
            rl.mutated("M1 a\nM1 a\n", rl.Control("twice", "M1 a", "M2 a", {}, "mismatch"))
        with self.assertRaises(RuntimeError):
            rl.mutated("M1 a\n", rl.Control("absent", "M9 a", "M2 a", {}, "mismatch"))

    def test_pinned_klt_prefers_a_matching_path_klt_then_uvx(self):
        self.assertEqual(rl.pinned_klt("/opt/klt"), ["/opt/klt"])
        run = mock.Mock(return_value=mock.Mock(stdout=f"klt {PIN}\n"))
        with mock.patch.object(rl.shutil, "which", side_effect=["/usr/bin/klt"]), \
                mock.patch.object(rl.subprocess, "run", run):
            self.assertEqual(rl.pinned_klt(), ["/usr/bin/klt"])
            self.assertEqual(run.call_args.args[0], ["/usr/bin/klt", "--version"])
        run = mock.Mock(return_value=mock.Mock(stdout="klt 0.0.1+gabc\n"))
        with mock.patch.object(rl.shutil, "which",
                               side_effect=["/usr/bin/klt", "/usr/bin/uvx"]), \
                mock.patch.object(rl.subprocess, "run", run):
            self.assertEqual(rl.pinned_klt(), ["/usr/bin/uvx", "--from",
                                               f"klayout-tools=={PIN}", "klt"])
        with mock.patch.object(rl.shutil, "which", side_effect=[None, None]):
            with self.assertRaises(rl.CannotVerify):
                rl.pinned_klt()


FLAKED = {"status": "inconclusive",
          "category_counts": {"device.combine_incomplete": 1}}


class TheSharedDispatch(unittest.TestCase):
    """The scratch compare and the native check the top driver runs through
    this one (issue #575), with klt stubbed."""

    def compare(self, *reports, request=REQUEST):
        """``compare_request`` over ``reports``, one klt reply per call."""
        klt = Klt(*[(json.dumps(report), "", 0) for report in reports])
        err = io.StringIO()
        with mock.patch.object(rl.subprocess, "run", klt), \
                contextlib.redirect_stderr(err):
            report = rl.compare_request(["klt"], request, "REF\n")
        return report, klt.calls, err.getvalue()

    def test_one_compare_in_a_scratch_directory_under_relative_names(self):
        request = {**REQUEST, "reference": {**REQUEST["reference"], "netlist": "x.spice"}}
        report, calls, err = self.compare({"status": "match"}, request=request)
        self.assertEqual((report, err), ({"status": "match"}, ""))
        [(argv, cwd, staged)] = calls
        self.assertEqual(argv, ["klt", "lvs", "req.json", "--format", "json"])
        self.assertEqual(staged, {
            "ref.spice": "REF\n",
            "req.json": json.dumps({**request, "reference": {
                **request["reference"], "netlist": "ref.spice"}})})
        self.assertEqual(pathlib.Path(cwd).resolve().parent,
                         pathlib.Path(tempfile.gettempdir()).resolve())
        self.assertFalse(pathlib.Path(cwd).exists())
        self.assertEqual(request["reference"]["netlist"], "x.spice")

    def test_the_combine_flake_is_retried_until_a_verdict_or_the_limit(self):
        report, calls, _ = self.compare(FLAKED, FLAKED, {"status": "match"})
        self.assertEqual((report, len(calls)), ({"status": "match"}, 3))
        report, calls, _ = self.compare(*[FLAKED] * (rl.FLAKE_RETRIES + 1))
        self.assertEqual((report, len(calls)), (FLAKED, rl.FLAKE_RETRIES + 1))

    def test_no_other_inconclusive_is_retried(self):
        for verdict in ({"status": "inconclusive", "category_counts": {"device.other": 1}},
                        {"status": "inconclusive"},
                        {"status": "inconclusive", "category_counts": None}):
            with self.subTest(verdict=verdict):
                report, calls, _ = self.compare(verdict, {"status": "match"})
                self.assertEqual((report, len(calls)), (verdict, 1))

    def test_invalid_json_passes_klts_stderr_on(self):
        for stdout in ("Traceback (most recent call last): ", ""):
            with self.subTest(stdout=stdout):
                klt = Klt((stdout, "klt: boom", 1))
                err = io.StringIO()
                with mock.patch.object(rl.subprocess, "run", klt), \
                        contextlib.redirect_stderr(err):
                    report = rl.compare_request(["klt"], REQUEST, "REF\n")
                self.assertEqual((report, err.getvalue(), len(klt.calls)),
                                 ({"status": None}, "klt: boom", 1))

    def test_the_controls_options_reach_the_staged_request(self):
        klt = Klt((json.dumps({"status": "match"}), "", 0))
        with mock.patch.object(rl.subprocess, "run", klt), \
                contextlib.redirect_stderr(io.StringIO()):
            rl.compare_reference(["klt"], "REF\n", {"combine_devices": False,
                                                     "compare_parameters": None})
        [(argv, _cwd, staged)] = klt.calls
        expected = {**OPTIONS, "combine_devices": False}
        del expected["compare_parameters"]
        staged = json.loads(staged["req.json"])
        self.assertEqual(argv, ["klt", "lvs", "req.json", "--format", "json"])
        self.assertEqual(staged["layout"]["file"], str(rl.LAYOUT))
        self.assertEqual(staged["options"], expected)
        self.assertEqual(staged["reference"]["netlist"], "ref.spice")

    def test_the_native_check_passes_klts_own_verdict_through(self):
        for rerun in (False, True):
            for code in (0, 3, 4):
                klt = Klt(("", "", code))
                with self.subTest(rerun=rerun, code=code), \
                        mock.patch.object(rl.subprocess, "run", klt):
                    self.assertEqual(rl.native_check(rl.REPORT, [], rerun=rerun, explicit="klt"),
                                     code)
                self.assertEqual(klt.calls, [(
                    ["klt", "lvs", "--check", rl.REPORT.name, *(["--rerun"] if rerun else [])],
                    HERE, {})])

    def test_drift_stops_the_check_before_klt_is_invoked(self):
        with mock.patch.object(rl.subprocess, "run", Klt()), \
                mock.patch.object(rl, "pinned_klt") as resolve, \
                mock.patch.object(rl, "reference_drift", return_value=["stale reference"]):
            for mode in ("--check", "--rerun"):
                for override in ([], ["--klt", "klt"]):
                    with self.subTest(mode=mode, override=override), \
                            contextlib.redirect_stderr(io.StringIO()) as err:
                        self.assertEqual(rl.main([mode, *override]), 3)
                        self.assertEqual(err.getvalue(), "reference drift: stale reference\n")
        resolve.assert_not_called()


if __name__ == "__main__":
    unittest.main()
