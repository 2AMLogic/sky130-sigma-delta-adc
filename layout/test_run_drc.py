"""Tests for the T1 item-3 DRC evidence and its driver (issues #31, #511). Run:

    python3 -I -m unittest discover -s layout -p 'test_*.py'

``layout/run_drc.py`` runs ``klt drc`` on the analog and the digital partition
and the assembled top under the pinned klt and commits the reports as T1
item 3. The deck runs are klt's, made when the driver regenerates the reports.
What this module pins, with no ``klt`` and no PDK, is what a silent drift
would corrupt:

- every cited report is ``clean`` with no waiver file (the DR-014 waiver
  lapsed when the comparator pin moved, DR-018) and a report that applied a
  waiver file is refused;
- the manifest cites each report by the layout hash it checked, and its
  ``coverage_disclosed`` is each report's own coverage block, verbatim;
- the verdict of record grades item 3 ``met`` in both partitions;
- the driver's gates, on fixtures.
"""
import copy
import hashlib
import json
import pathlib
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parent
sys.path.insert(0, str(HERE))

import run_drc as rd  # noqa: E402

MANIFEST = json.loads((REPO / rd.MANIFEST).read_text())
VERDICT = json.loads((REPO / "manifests/sky130-sigma-delta-adc.signoff.json").read_text())
PIN = rd.klt_pin()
STAMP = json.loads((REPO / rd.PDK_PIN).read_text())["sources_stamp"]
ASSEMBLY_REL, DIGITAL_REL, TOP_REL = rd.committed_reports()
ASSEMBLY = json.loads((REPO / ASSEMBLY_REL).read_text())
DIGITAL = json.loads((REPO / DIGITAL_REL).read_text())
TOP_REPORT = json.loads((REPO / TOP_REL).read_text())
PARTITIONS = ((rd.ANALOG, ASSEMBLY), (rd.DIGITAL, DIGITAL), (rd.TOP, TOP_REPORT))

#: Every file the gates read, for the mirrored trees below.
GATE_INPUTS = (rd.MANIFEST, rd.PIN_FILE, rd.PDK_PIN, rd.ANALOG.layout, rd.DIGITAL.layout,
               rd.TOP.layout, *rd.committed_reports())


def sha256_of(path):
    return "sha256:" + hashlib.sha256(pathlib.Path(path).read_bytes()).hexdigest()


def verdict_row(item, partition):
    return next(i for i in VERDICT["items"]
                if i["id"] == item and i["partition"] == partition)


def set_at(report, value, *path):
    """A deep copy of ``report`` with ``value`` at ``path``."""
    top = copy.deepcopy(report)
    node = top
    for key in path[:-1]:
        node = node[key]
    node[path[-1]] = value
    return top


class TheCommittedEvidence(unittest.TestCase):
    def test_the_gates_pass(self):
        self.assertEqual(rd.evidence_problems(), [])

    def test_there_is_no_waiver_file_and_no_waiver_in_any_report(self):
        self.assertFalse((REPO / "layout/analog/drc_waivers.json").exists())
        for target, report in PARTITIONS:
            with self.subTest(target.key):
                self.assertNotIn("waived_count", report)
                self.assertIsNone(report["provenance"].get("waivers"))
                self.assertEqual(rd.report_problems(report, PIN, STAMP), [])

    def test_every_partition_is_clean_with_zero_violations(self):
        for target, report in PARTITIONS:
            with self.subTest(target.key):
                self.assertEqual((report["status"], report["violation_count"],
                                  report["violations"]), ("clean", 0, []))
                self.assertEqual((report["deck"], report["top"]), (rd.DECK, target.top))

    def test_the_manifest_cites_each_report_under_the_disclosure_ratchet(self):
        self.assertIs(MANIFEST["require_coverage_disclosure"], True)
        for key, report, rel in ((rd.ANALOG.key, ASSEMBLY, ASSEMBLY_REL),
                                 (rd.DIGITAL.key, DIGITAL, DIGITAL_REL),
                                 (rd.TOP.key, TOP_REPORT, TOP_REL)):
            entry = MANIFEST["evidence"][key]
            self.assertEqual(entry["file"], rel)
            self.assertEqual(entry["coverage_disclosed"], rd.disclosed(report))
            for field in rd.COVERAGE_FIELDS:
                self.assertEqual(entry["coverage_disclosed"][field], report["coverage"][field])

    def test_each_pin_is_the_layout_the_report_hashed(self):
        for target, report in PARTITIONS:
            with self.subTest(target.key):
                digest = sha256_of(REPO / target.layout)
                self.assertEqual(MANIFEST["evidence"][target.key]["content_hash"], digest)
                self.assertEqual(report["provenance"]["input"],
                                 {"content_hash": digest, "role": "layout"})
                self.assertEqual(report["file"], {"path": target.layout, "scope": "repo"})

    def test_one_released_deck_and_the_pinned_build_for_the_whole_claim(self):
        decks = {r["provenance"]["deck"]["content_hash"] for _, r in PARTITIONS}
        self.assertEqual(len(decks), 1)
        for _, report in PARTITIONS:
            self.assertTrue(report["provenance"]["deck"]["released"])
            self.assertEqual(report["provenance"]["klt_version"], PIN)
            self.assertEqual(report["provenance"]["pdk"]["version"], STAMP)
            self.assertFalse(report["provenance"]["klayout_version_mismatch"])

    def test_the_analog_stream_was_built_on_the_pinned_comparator(self):
        lock = json.loads((REPO / "reuse.lock.json").read_text())
        pin = next(i["commit"] for i in lock["imports"] if i["block"] == "comparator")
        self.assertEqual(pin, "67105a8dd507d9634a5ee930fec88c1c7f0782dd")
        provenance = (REPO / "layout/analog/comparator/PROVENANCE.md").read_text()
        self.assertIn(pin, provenance)
        self.assertIn(sha256_of(REPO / "layout/analog/comparator/comparator.gds")[len("sha256:"):],
                      provenance)

    def test_the_decision_record_discharges_the_waiver(self):
        text = (REPO / "spec/decisions/DR-018-comparator-pin-bump.md").read_text()
        self.assertIn("DR-014", text)
        self.assertIn("Discharged",
                      (REPO / "spec/decisions/DR-014-vendored-comparator-drc-waiver.md").read_text())
        self.assertIn("DR-018-comparator-pin-bump.md", (REPO / "spec/README.md").read_text())

    def test_the_verdict_of_record_grades_item_3_met_in_both_partitions(self):
        for key, report, partition in ((rd.ANALOG.key, ASSEMBLY, "analog"),
                                       (rd.DIGITAL.key, DIGITAL, "digital")):
            row = verdict_row(3, partition)
            self.assertEqual((row["status"], row["reason"]), ("met", None))
            citation = row["citation"]
            self.assertEqual(citation["file"], MANIFEST["evidence"][key]["file"])
            self.assertEqual((citation["kind"], citation["check_status"]), ("drc", "clean"))
            self.assertEqual(citation["content_hash"], report["provenance"]["input"]["content_hash"])
            self.assertIs(citation["input_verified"], True)
            self.assertEqual(citation["coverage"], rd.disclosed(report))
        met = [row for row in VERDICT["items"] if row["status"] == "met"]
        self.assertEqual(VERDICT["t1_met_count"], len(met))
        self.assertEqual(sum(row["id"] == 3 for row in met), 2)

    def test_the_superseded_digital_report_is_stale_under_the_pin(self):
        """The #82 report stays as history; it ran on another deck."""
        old = json.loads((REPO / "layout/digital/drc-decimator.report.json").read_text())
        self.assertEqual(old["status"], "clean")
        self.assertIn(f"produced by klt {old['provenance']['klt_version']}, the pin is {PIN}",
                      rd.report_problems(old, PIN, STAMP))
        self.assertNotEqual(old["provenance"]["deck"]["content_hash"],
                            DIGITAL["provenance"]["deck"]["content_hash"])


class TheGatesOnFixtures(unittest.TestCase):
    def clean(self, **override):
        report = {"status": "clean", "violations": [], "violation_count": 0,
                  "metrics": {"drc__error__count": 0},
                  "coverage": {"nothing_checked": False, "skipped": []},
                  "provenance": {"klt_version": PIN, "klayout_version_mismatch": False,
                                 "deck": {"released": True}, "pdk": {"version": STAMP}}}
        report.update(override)
        return report

    def test_a_clean_report_passes(self):
        self.assertEqual(rd.report_problems(self.clean(), PIN, STAMP), [])

    def test_every_way_a_report_is_not_clean_evidence_is_named(self):
        cases = {
            "status is 'violations'": self.clean(status="violations"),
            "1 unwaived": self.clean(violation_count=1),
            "drc__error__count is 3": set_at(self.clean(), 3, "metrics", "drc__error__count"),
            "truncated": self.clean(violations_truncated=True),
            "nothing was checked": set_at(self.clean(), True, "coverage", "nothing_checked"),
            "2 rule(s) skipped": set_at(self.clean(), [{"id": "a.1"}, {"id": "b.1"}],
                                        "coverage", "skipped"),
            "a waiver file was applied": self.clean(waived_count=0),
            "produced by klt 0.8.0": set_at(self.clean(), "0.8.0", "provenance", "klt_version"),
            "not the tested one": set_at(self.clean(), True, "provenance",
                                         "klayout_version_mismatch"),
            "not a released build": set_at(self.clean(), False, "provenance", "deck", "released"),
            "the PDK is 'other'": set_at(self.clean(), "other", "provenance", "pdk", "version"),
        }
        for text, report in cases.items():
            with self.subTest(text):
                problems = rd.report_problems(report, PIN, STAMP)
                self.assertTrue(any(text in problem for problem in problems), problems)

    def test_a_waiver_recorded_in_the_provenance_alone_is_refused(self):
        report = set_at(self.clean(), {"file": "w.json", "content_hash": "sha256:0"},
                        "provenance", "waivers")
        self.assertIn("a waiver file was applied", rd.report_problems(report, PIN, STAMP))


class TheMirroredTree(unittest.TestCase):
    """`evidence_problems` on a copy of the tree with one file tampered with."""

    def mirror(self, tampered: dict[str, object]) -> pathlib.Path:
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        root = pathlib.Path(scratch.name)
        for rel in GATE_INPUTS:
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            (root / rel).symlink_to(REPO / rel)
        for rel, payload in tampered.items():
            (root / rel).unlink()
            (root / rel).write_text(json.dumps(payload, indent=2) + "\n")
        return root

    def test_an_untampered_mirror_passes(self):
        self.assertEqual(rd.evidence_problems(self.mirror({})), [])

    def test_a_stale_pin_and_an_undisclosed_gap_are_named(self):
        manifest = copy.deepcopy(MANIFEST)
        manifest["evidence"][rd.ANALOG.key]["content_hash"] = "sha256:" + "0" * 64
        del manifest["evidence"][rd.DIGITAL.key]["coverage_disclosed"]["rules_skipped"][0]
        problems = rd.evidence_problems(self.mirror({rd.MANIFEST: manifest}))
        self.assertIn(f"{rd.ANALOG.key}: the manifest pin is not the report's input content hash",
                      problems)
        self.assertIn(f"{rd.DIGITAL.key}: coverage_disclosed is not the report's own coverage block",
                      problems)

    def test_switching_the_ratchet_off_is_named(self):
        manifest = copy.deepcopy(MANIFEST)
        manifest["require_coverage_disclosure"] = False
        problems = rd.evidence_problems(self.mirror({rd.MANIFEST: manifest}))
        self.assertIn("the manifest does not switch on require_coverage_disclosure", problems)

    def test_a_waived_report_is_named(self):
        report = copy.deepcopy(ASSEMBLY)
        report["waived_count"] = 0
        problems = rd.evidence_problems(self.mirror({ASSEMBLY_REL: report}))
        self.assertTrue(any("a waiver file was applied" in problem for problem in problems))

    def test_a_violation_in_the_analog_report_is_named(self):
        report = set_at(ASSEMBLY, "violations", "status")
        report["violation_count"] = 3
        problems = rd.evidence_problems(self.mirror({ASSEMBLY_REL: report}))
        self.assertTrue(any("status is 'violations'" in problem for problem in problems))

    def test_a_stale_top_pin_is_named(self):
        manifest = copy.deepcopy(MANIFEST)
        manifest["evidence"][rd.TOP.key]["content_hash"] = "sha256:" + "0" * 64
        problems = rd.evidence_problems(self.mirror({rd.MANIFEST: manifest}))
        self.assertIn(f"{rd.TOP.key}: the manifest pin is not the report's input content hash",
                      problems)

    def test_a_report_for_another_stream_is_named(self):
        report = set_at(ASSEMBLY, "sha256:" + "0" * 64, "provenance", "input", "content_hash")
        problems = rd.evidence_problems(self.mirror({ASSEMBLY_REL: report}))
        self.assertTrue(any("did not check the committed" in problem for problem in problems))

    def test_missing_evidence_is_named(self):
        root = self.mirror({})
        (root / DIGITAL_REL).unlink()
        self.assertEqual(rd.evidence_problems(root), [f"cited evidence is missing: {DIGITAL_REL}"])


class RegenerateOnStubs(unittest.TestCase):
    """`regenerate` itself, with `drc` and `resolve_pdk` stubbed: no klt, no PDK."""

    def run_regenerate(self, reply):
        import contextlib
        import io
        real = rd.resolve_pdk, rd.drc
        rd.resolve_pdk = lambda klt: []
        rd.drc = lambda klt, layout, top, *extra: reply(layout, extra)
        err = io.StringIO()
        try:
            with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
                code = rd.regenerate(["klt"])
        finally:
            rd.resolve_pdk, rd.drc = real
        return code, err.getvalue()

    def test_a_missing_verdict_in_any_deck_run_stops_before_any_gate(self):
        code, err = self.run_regenerate(lambda layout, extra: {"error": "boom"})
        self.assertEqual(code, 1)
        self.assertIn("run wrote no verdict", err)

    def test_no_run_is_given_a_waiver_file(self):
        seen = []

        def reply(layout, extra):
            seen.append(extra)
            return {"error": "stop"}
        self.run_regenerate(reply)
        self.assertTrue(seen)
        for extra in seen:
            self.assertNotIn("--waivers", extra)


class WhichFiles(unittest.TestCase):
    def test_the_reports_belong_to_their_runs(self):
        self.assertEqual(rd.timestamp_of(ASSEMBLY_REL), "20261209T211532Z")
        self.assertEqual(rd.timestamp_of(DIGITAL_REL), "20261209T030003Z")
        self.assertEqual(rd.timestamp_of(TOP_REL), "20261209T211759Z")

    def test_a_report_without_a_stamp_is_not_this_flows(self):
        for name in ("layout/digital/drc-decimator.report.json", "drc.json",
                     "drc-modulator-2026-09-09.report.json"):
            with self.subTest(name), self.assertRaises(ValueError):
                rd.timestamp_of(name)

    def test_the_citations_lead_to_the_reports(self):
        stamp = "20000101T000000Z"
        manifest = copy.deepcopy(MANIFEST)
        manifest["evidence"][rd.ANALOG.key] = f"layout/analog/drc-modulator-{stamp}.report.json"
        manifest["evidence"][rd.DIGITAL.key] = {
            "file": f"layout/digital/drc-decimator-{stamp}.report.json"}
        del manifest["evidence"][rd.TOP.key]
        with tempfile.TemporaryDirectory() as scratch:
            root = pathlib.Path(scratch)
            (root / rd.MANIFEST).parent.mkdir(parents=True)
            (root / rd.MANIFEST).write_text(json.dumps(manifest))
            self.assertEqual(rd.committed_reports(root), (
                f"layout/analog/drc-modulator-{stamp}.report.json",
                f"layout/digital/drc-decimator-{stamp}.report.json"))
            manifest["evidence"][rd.TOP.key] = {"file": f"layout/top/drc-adc_top-{stamp}.report.json"}
            (root / rd.MANIFEST).write_text(json.dumps(manifest))
            self.assertEqual(rd.committed_reports(root)[-1],
                             f"layout/top/drc-adc_top-{stamp}.report.json")


if __name__ == "__main__":
    unittest.main()
