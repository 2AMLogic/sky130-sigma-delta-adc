"""Tests for the assembled top's LVS evidence and its driver (issue #558). Run:

    python3 -I -m unittest discover -s layout -p 'test_*.py'

No ``klt`` and no PDK: the compare is klt's, run when
``layout/top/run_lvs.py`` regenerates the report or runs its controls.  Pinned
here is what a silent drift would corrupt: the generated reference and request,
the report's binding to the committed stream, the drift gate itself, the
corruptions the controls make, and that the compare and the check go through
the analog driver's under this driver's own request (issue #575).
"""
import contextlib
import hashlib
import importlib.util
import io
import json
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

HERE = pathlib.Path(__file__).resolve().parent
TOP = HERE / "top"

_spec = importlib.util.spec_from_file_location("top_run_lvs", TOP / "run_lvs.py")
rl = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rl)

sys.path.insert(0, str(HERE / "analog"))

from layout_test_common import Klt  # noqa: E402

REPORT = json.loads(rl.REPORT.read_text())
REQUEST = json.loads(rl.REQUEST.read_text())
ANALOG = json.loads(rl.analog.REQUEST.read_text())


def sha256(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class Evidence(unittest.TestCase):
    def test_nothing_has_drifted(self):
        self.assertEqual(rl.reference_drift(), [])

    def test_report_is_a_clean_match_of_the_committed_stream(self):
        self.assertEqual(rl.analog.report_problems(REPORT), [])
        self.assertEqual(REPORT["top"], "adc_top")
        self.assertEqual(REPORT["environment"]["layout_sha256"], sha256(rl.LAYOUT))
        self.assertEqual(REPORT["environment"]["reference_sha256"], sha256(rl.REFERENCE))

    def test_the_four_rails_pair_one_to_one(self):
        pairs = {(n["layout"], n["reference"]) for n in REPORT["net_correspondence"]
                 if n["layout"] in rl.RAILS}
        self.assertEqual(pairs, {(rail, rail.upper()) for rail in rl.RAILS})

    def test_request_keeps_the_modulator_compares_options(self):
        for key, value in ANALOG["options"].items():
            if key != "flatten_reference" and key != "supply_nets":
                self.assertEqual(REQUEST["options"][key], value, key)
        self.assertEqual(REQUEST["options"]["supply_nets"], list(rl.RAILS))

    def test_ports_are_the_streams(self):
        self.assertEqual(set(REQUEST["layout"]["declared_pins"]), rl.stream_ports())


class Reference(unittest.TestCase):
    def setUp(self):
        self.text = rl.reference_text()
        self.netlist = rl.parse_verilog(rl.VERILOG.read_text())

    def test_every_decimator_instance_has_its_supplies(self):
        cards = self.text.replace("\n+", "").split(".subckt decimator ")[1]
        cards = cards.split(".ends decimator")[0].splitlines()[1:]
        taps = rl.tap_names(rl.DEF.read_text())
        self.assertEqual(len(cards), len(self.netlist.instances) + len(taps))
        for line in cards[:len(self.netlist.instances)]:
            self.assertEqual(line.split()[-4:-1], ["VDDD", "VDDD", "VSSD"], line)

    def test_the_netlists_are_in_it_byte_for_byte(self):
        for path in rl.analog.netlist_paths():
            self.assertIn(path.read_text(), self.text)

    def test_a_change_to_any_source_changes_the_reference(self):
        sources = [*rl.analog.netlist_paths(), rl.VERILOG, rl.DEF]
        edits = {rl.VERILOG: (".din", ".din_"), rl.DEF: ("TAP_TAPCELL_ROW_0_0 ", "TAP_X ")}
        for index, path in enumerate(sources):
            old, new = edits.get(path, ("\n", "\n* changed\n"))
            with tempfile.TemporaryDirectory() as scratch:
                changed = pathlib.Path(scratch) / path.name
                changed.write_text(path.read_text().replace(old, new, 1)
                                   if path != rl.VERILOG else
                                   path.read_text().replace("(din)", "(rst)", 1))
                copies = [*sources[:index], changed, *sources[index + 1:]]
                self.assertNotEqual(
                    rl.reference_text(copies[:3], copies[3], copies[4]), self.text, path.name)

    def test_a_changed_stream_is_drift(self):
        with tempfile.TemporaryDirectory() as scratch:
            changed = pathlib.Path(scratch) / "adc_top.gds"
            changed.write_bytes(rl.LAYOUT.read_bytes() + b"\0\0")
            with mock.patch.object(rl, "LAYOUT", changed):
                self.assertTrue(any("adc_top.gds" in d for d in rl.reference_drift()))

    def test_an_unread_statement_is_an_error(self):
        text = rl.VERILOG.read_text().replace("endmodule", " assign a = b;\nendmodule")
        with self.assertRaisesRegex(RuntimeError, "unread"):
            rl.parse_verilog(text)


class Controls(unittest.TestCase):
    def test_every_reference_control_changes_the_reference(self):
        text = rl.reference_text()
        for control in rl.CONTROLS:
            self.assertNotEqual(control.corrupt(text), text, control.name)

    def test_taps_can_be_taken_out(self):
        self.assertNotIn(rl.TAP, rl.without_taps(rl.reference_text()).split(".ends adc_top")[1])

    def test_layout_controls(self):
        data = rl.LAYOUT.read_bytes()
        self.assertEqual(b"".join(e for _, e in rl.elements(data)), data)
        self.assertLess(len(rl.open_bitstream_layout(data)), len(data))
        self.assertGreater(len(rl.bridged_grounds_layout(data)), len(data))


class Dispatch(unittest.TestCase):
    """The compare and the check are the analog driver's, run under this
    driver's own request; klt is stubbed."""

    def compare(self, replies, *args, **kwargs):
        klt = Klt(*replies)
        err = io.StringIO()
        with mock.patch.object(rl.subprocess, "run", klt), contextlib.redirect_stderr(err):
            report = rl.compare(["klt"], *args, **kwargs)
        return report, klt.calls, err.getvalue()

    def test_compare_stages_this_layout_and_tap_choice_with_the_reference(self):
        scratch = pathlib.Path(tempfile.gettempdir()) / "layout-bitstream-open.gds"
        for layout, flatten in ((rl.LAYOUT, False), (rl.LAYOUT, True), (scratch, True)):
            with self.subTest(layout=layout.name, flatten_taps=flatten):
                expected = json.loads(rl.REQUEST.read_text())
                expected["layout"]["file"] = str(layout)
                if flatten:
                    expected["layout"]["abstract_cells"].remove(rl.TAP)
                expected["reference"]["netlist"] = "ref.spice"
                mismatch = {"status": "mismatch", "error_count": 1}
                report, calls, err = self.compare(
                    [(json.dumps(mismatch), "", 0)], layout, "REF\n", flatten_taps=flatten)
                [(argv, cwd, staged)] = calls
                self.assertEqual((report, err), (mismatch, ""))
                self.assertEqual(argv, ["klt", "lvs", "req.json", "--format", "json"])
                self.assertEqual(json.loads(staged["req.json"]), expected)
                self.assertEqual(staged["ref.spice"], "REF\n")
                self.assertFalse(pathlib.Path(cwd).exists())

    def test_invalid_json_passes_klts_stderr_on(self):
        report, calls, err = self.compare(
            [("Traceback (most recent call last): ", "klt: boom", 1)], rl.LAYOUT, "REF\n")
        self.assertEqual((report, err, len(calls)), ({"status": None}, "klt: boom", 1))

    def test_the_check_stops_at_drift_before_klt_is_invoked(self):
        with mock.patch.object(rl.subprocess, "run", Klt()), \
                mock.patch.object(rl.analog, "pinned_klt") as resolve, \
                mock.patch.object(rl, "reference_drift", return_value=["stale"]):
            for mode in ("--check", "--rerun"):
                for override in ([], ["--klt", "klt"]):
                    with self.subTest(mode=mode, override=override), \
                            contextlib.redirect_stderr(io.StringIO()) as err:
                        self.assertEqual(rl.main([mode, *override]), 3)
                        self.assertEqual(err.getvalue(), "reference drift: stale\n")
        resolve.assert_not_called()

    def test_the_check_is_klts_own_of_the_committed_report_from_its_directory(self):
        klt = Klt(("", "", 3))
        with mock.patch.object(rl.subprocess, "run", klt), \
                mock.patch.object(rl, "reference_drift", return_value=[]):
            self.assertEqual(rl.main(["--rerun", "--klt", "klt"]), 3)
        self.assertEqual(klt.calls, [(
            ["klt", "lvs", "--check", "lvs-adc_top.report.json", "--rerun"], TOP, {})])


if __name__ == "__main__":
    unittest.main()
