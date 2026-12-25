"""Tests for the assembled top's LVS evidence and its driver (issue #558). Run:

    python3 -I -m unittest discover -s layout -p 'test_*.py'

No ``klt`` and no PDK: the compare is klt's, run when
``layout/top/run_lvs.py`` regenerates the report or runs its controls.  Pinned
here is what a silent drift would corrupt: the generated reference and request,
the report's binding to the committed stream, the drift gate itself, and the
corruptions the controls make.
"""
import hashlib
import importlib.util
import json
import pathlib
import tempfile
import unittest
from unittest import mock

HERE = pathlib.Path(__file__).resolve().parent
TOP = HERE / "top"

_spec = importlib.util.spec_from_file_location("top_run_lvs", TOP / "run_lvs.py")
rl = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rl)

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


if __name__ == "__main__":
    unittest.main()
