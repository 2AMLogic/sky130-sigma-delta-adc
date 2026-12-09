"""Tests for the T1 item-3 DRC evidence and its driver (issue #31). Run:

    python3 -I -m unittest discover -s layout -p 'test_*.py'

``layout/run_drc.py`` runs ``klt drc`` on the analog and the digital partition
under the pinned klt and commits the reports as the two halves of T1 item 3.
The deck runs are klt's, made when the driver regenerates the reports. What
this module pins, with no ``klt`` and no PDK, is what a silent drift would
corrupt:

- the analog report is clean only by waiver: every waived marker is the
  vendored comparator's own, at the same rule and place as in the bare-cell
  report, and the waiver file reaches nothing else (DR-014);
- the bare-cell report checked the comparator stream the assembly was
  generated from, and the native-deck diagnostic supports what the waiver
  justifications say about it;
- the manifest cites both reports by the layout hash each checked, and its
  ``coverage_disclosed`` is each report's own coverage block, verbatim;
- the verdict of record grades item 3 ``met`` in both partitions;
- the driver's gates, on fixtures.
"""
import copy
import hashlib
import json
import pathlib
import re
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "analog"))

import run_drc as rd  # noqa: E402
from layout_test_common import load_generator  # noqa: E402

GM = load_generator("gen_modulator.py")
MANIFEST = json.loads((REPO / rd.MANIFEST).read_text())
VERDICT = json.loads((REPO / "manifests/sky130-sigma-delta-adc.signoff.json").read_text())
PIN = rd.klt_pin()
STAMP = json.loads((REPO / rd.PDK_PIN).read_text())["sources_stamp"]
ASSEMBLY_REL, BARE_REL, DIGITAL_REL, TOP_REL = rd.committed_reports()
NATIVE_REL = rd.native_report(ASSEMBLY_REL)
ASSEMBLY = json.loads((REPO / ASSEMBLY_REL).read_text())
BARE = json.loads((REPO / BARE_REL).read_text())
DIGITAL = json.loads((REPO / DIGITAL_REL).read_text())
TOP_REPORT = json.loads((REPO / TOP_REL).read_text())
NATIVE = json.loads((REPO / NATIVE_REL).read_text())
WAIVER_DOC = json.loads((REPO / rd.WAIVERS).read_text())
PLACED = json.loads((REPO / rd.ROUTE_SUMMARY).read_text())["cells"][rd.VENDORED_INSTANCE]
DECISION = "spec/decisions/DR-014-vendored-comparator-drc-waiver.md"

#: Every file the gates read, for the mirrored trees below.
GATE_INPUTS = (rd.MANIFEST, rd.PIN_FILE, rd.PDK_PIN, rd.WAIVERS, rd.ROUTE_SUMMARY,
               rd.COMPARATOR, rd.TOP_ASSEMBLY, rd.TOP.layout, *rd.committed_reports(), NATIVE_REL)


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

    def test_the_manifest_cites_both_partitions_under_the_disclosure_ratchet(self):
        self.assertIs(MANIFEST["require_coverage_disclosure"], True)
        for key, report, rel in ((rd.ANALOG.key, ASSEMBLY, ASSEMBLY_REL),
                                 (rd.DIGITAL.key, DIGITAL, DIGITAL_REL)):
            entry = MANIFEST["evidence"][key]
            self.assertEqual(entry["file"], rel)
            self.assertEqual(entry["coverage_disclosed"], rd.disclosed(report))
            for field in rd.COVERAGE_FIELDS:
                self.assertEqual(entry["coverage_disclosed"][field], report["coverage"][field])

    def test_each_pin_is_the_layout_the_report_hashed(self):
        for key, target in ((rd.ANALOG.key, rd.ANALOG), (rd.DIGITAL.key, rd.DIGITAL)):
            report = {rd.ANALOG.key: ASSEMBLY, rd.DIGITAL.key: DIGITAL}[key]
            digest = sha256_of(REPO / target.layout)
            self.assertEqual(MANIFEST["evidence"][key]["content_hash"], digest)
            self.assertEqual(report["provenance"]["input"],
                             {"content_hash": digest, "role": "layout"})
            self.assertEqual(report["file"], {"path": target.layout, "scope": "repo"})
            self.assertEqual((report["deck"], report["top"]), (rd.DECK, target.top))

    def test_one_released_deck_and_the_pinned_build_for_the_whole_claim(self):
        decks = {r["provenance"]["deck"]["content_hash"] for r in (ASSEMBLY, BARE, DIGITAL)}
        self.assertEqual(len(decks), 1)
        for report in (ASSEMBLY, BARE, DIGITAL):
            self.assertTrue(report["provenance"]["deck"]["released"])
            self.assertEqual(report["provenance"]["klt_version"], PIN)
            self.assertEqual(report["provenance"]["pdk"]["version"], STAMP)
            self.assertFalse(report["provenance"]["klayout_version_mismatch"])

    def test_the_digital_report_is_clean_without_waivers(self):
        self.assertEqual(rd.report_problems(DIGITAL, PIN, STAMP, waived=False), [])
        self.assertNotIn("waived_count", DIGITAL)

    def test_the_analog_report_is_clean_only_by_waiver(self):
        self.assertEqual(rd.report_problems(ASSEMBLY, PIN, STAMP, waived=True), [])
        self.assertEqual(ASSEMBLY["waived_count"], len(ASSEMBLY["waived"]))
        self.assertEqual(sum(ASSEMBLY["waived_rule_counts"].values()), ASSEMBLY["waived_count"])
        self.assertEqual(ASSEMBLY["unused_waivers"], [])

    def test_every_waived_marker_is_the_vendored_cells_own(self):
        dbu = ASSEMBLY["dbu_um"]
        origin = PLACED["origin_um"]
        dx, dy = round(origin["x"] / dbu), round(origin["y"] / dbu)
        bare = sorted((m["rule"], m["bbox"]["left"] + dx, m["bbox"]["bottom"] + dy,
                       m["bbox"]["right"] + dx, m["bbox"]["top"] + dy)
                      for m in BARE["violations"])
        waived = sorted((m["rule"], m["bbox"]["left"], m["bbox"]["bottom"],
                         m["bbox"]["right"], m["bbox"]["top"]) for m in ASSEMBLY["waived"])
        self.assertEqual(waived, bare)
        self.assertEqual(BARE["status"], "violations")
        self.assertEqual(BARE["rule_counts"], ASSEMBLY["waived_rule_counts"])

    def test_one_marker_is_waived_under_the_container_cells_name(self):
        """The bare cell's one unattributed marker reaches past the placed
        bounding box, so klt files it under the cell that holds this block's
        own wiring; it touches the placed comparator (DR-014)."""
        dbu = ASSEMBLY["dbu_um"]
        origin = PLACED["origin_um"]
        dx, dy = round(origin["x"] / dbu), round(origin["y"] / dbu)
        inside = [m for m in ASSEMBLY["waived"]
                  if (m.get("source_path") or [None])[0] == rd.VENDORED_CELL]
        odd = [m for m in ASSEMBLY["waived"] if m not in inside]
        self.assertEqual(len(odd), 1)
        self.assertEqual((odd[0]["rule"], odd[0]["source_cell"], odd[0]["source_path"]),
                         ("poly.endcap.diff.1", "GUARDRING__core",
                          ["guardring__GUARDRING", "GUARDRING__core"]))
        self.assertTrue(rd.touches(odd[0], PLACED["bbox_um"], dbu))
        unattributed = [m for m in BARE["violations"] if m["source_cell"] is None]
        self.assertEqual(len(unattributed), 1)
        self.assertEqual(unattributed[0]["rule"], odd[0]["rule"])
        self.assertEqual([unattributed[0]["bbox"][key] + shift for key, shift in
                          (("left", dx), ("bottom", dy), ("right", dx), ("top", dy))],
                         [odd[0]["bbox"][key] for key in ("left", "bottom", "right", "top")])

    def test_the_waiver_file_is_exact_and_fully_exercised(self):
        entries = WAIVER_DOC["waivers"]
        pairs = {(e["cell"], e["rule"]) for e in entries}
        self.assertEqual(len(pairs), len(entries))
        for entry in entries:
            self.assertEqual(set(entry), rd.WAIVER_KEYS)
            self.assertTrue(all(value.strip() for value in entry.values()), entry)
            self.assertFalse(set(entry["rule"]) & rd.GLOB_CHARS, entry)
        exercised = {(r["source_cell"], r["rule"]) for r in ASSEMBLY["source_cell_rollup"]}
        self.assertEqual(pairs, exercised)
        self.assertEqual(rd.waiver_problems(
            ASSEMBLY, BARE, WAIVER_DOC, sha256_of(REPO / rd.WAIVERS), PLACED,
            ASSEMBLY["dbu_um"]), [])
        self.assertEqual(ASSEMBLY["provenance"]["waivers"],
                         {"file": rd.WAIVERS, "content_hash": sha256_of(REPO / rd.WAIVERS)})

    def test_the_bare_report_checked_the_pinned_comparator(self):
        digest = "sha256:" + GM.CELL_STREAMS[rd.VENDORED_INSTANCE][2]
        self.assertEqual(sha256_of(REPO / rd.COMPARATOR), digest)
        self.assertEqual(BARE["provenance"]["input"]["content_hash"], digest)
        self.assertEqual(BARE["file"], {"path": rd.COMPARATOR, "scope": "repo"})
        self.assertEqual(BARE["top"], GM.CELL_STREAMS[rd.VENDORED_INSTANCE][1])
        self.assertEqual(rd.bare_problems(BARE, ASSEMBLY, digest), [])

    def test_the_native_diagnostic_says_what_the_waivers_say(self):
        """107 of the 158 markers are the PDK's own deck's findings (the via
        enclosures); the other three rules it did not report (DR-014)."""
        self.assertEqual(rd.native_problems(BARE, NATIVE), [])
        self.assertEqual(set(NATIVE["rule_counts"]), set(rd.NATIVE_CORROBORATED.values()))
        confirmed = sum(NATIVE["rule_counts"].values())
        self.assertEqual(confirmed, sum(ASSEMBLY["waived_rule_counts"][rule]
                                        for rule in rd.NATIVE_CORROBORATED))
        for entry in WAIVER_DOC["waivers"]:
            said = ("Confirmed real by the PDK's own deck" in entry["justification"])
            self.assertEqual(said, entry["rule"] in rd.NATIVE_CORROBORATED, entry)

    def test_the_decision_record_names_each_waived_rule_and_its_count(self):
        text = (REPO / DECISION).read_text()
        table = dict((rule, int(count)) for rule, count in
                     re.findall(r"^\| `([^`]+)` \| (\d+) \|", text, re.M))
        self.assertEqual(table, ASSEMBLY["waived_rule_counts"])
        self.assertIn(pathlib.Path(DECISION).name,
                      (REPO / "spec/README.md").read_text())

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
                      rd.report_problems(old, PIN, STAMP, waived=False))
        self.assertNotEqual(old["provenance"]["deck"]["content_hash"],
                            DIGITAL["provenance"]["deck"]["content_hash"])


class TheAssembledTop(unittest.TestCase):
    def test_the_top_is_clean_by_the_same_waiver_and_the_same_markers(self):
        self.assertEqual(TOP_REPORT["status"], "clean")
        self.assertEqual(TOP_REPORT["violation_count"], 0)
        self.assertEqual(TOP_REPORT["waived_rule_counts"], BARE["rule_counts"])
        self.assertEqual(TOP_REPORT["provenance"]["deck"], ASSEMBLY["provenance"]["deck"])
        self.assertEqual((TOP_REPORT["deck"], TOP_REPORT["top"]), (rd.DECK, rd.TOP.top))

    def test_the_pin_is_the_committed_top_stream_and_the_coverage_is_the_reports_own(self):
        entry = MANIFEST["evidence"][rd.TOP.key]
        self.assertEqual(entry["file"], TOP_REL)
        self.assertEqual(entry["content_hash"], sha256_of(REPO / rd.TOP.layout))
        self.assertEqual(entry["coverage_disclosed"], rd.disclosed(TOP_REPORT))

    def test_the_comparator_is_moved_by_the_modulators_placement_in_the_top(self):
        assembly = json.loads((REPO / rd.TOP_ASSEMBLY).read_text())
        placed = rd.placed_in_top(PLACED, assembly)
        dx, dy = assembly["placement"]["modulator"]["origin"]
        self.assertEqual(placed["origin_um"]["x"], PLACED["origin_um"]["x"] + dx)
        self.assertEqual(placed["bbox_um"]["y1"], PLACED["bbox_um"]["y1"] + dy)
        rotated = copy.deepcopy(assembly)
        rotated["placement"]["modulator"]["orientation"] = "r90"
        with self.assertRaises(ValueError):
            rd.placed_in_top(PLACED, rotated)

    def test_the_top_gate_names_a_waived_marker_the_bare_cell_does_not_have(self):
        shifted = copy.deepcopy(TOP_REPORT)
        shifted["waived"][0]["bbox"]["left"] += 1000
        problems = rd.waiver_problems(
            shifted, BARE, WAIVER_DOC, sha256_of(REPO / rd.WAIVERS),
            rd.placed_in_top(PLACED, json.loads((REPO / rd.TOP_ASSEMBLY).read_text())),
            shifted["dbu_um"])
        self.assertTrue(any("not the bare cell's violations" in p for p in problems))


class TheGatesOnFixtures(unittest.TestCase):
    def clean(self, **override):
        report = {"status": "clean", "violations": [], "violation_count": 0,
                  "metrics": {"drc__error__count": 0},
                  "coverage": {"nothing_checked": False, "skipped": []},
                  "provenance": {"klt_version": PIN, "klayout_version_mismatch": False,
                                 "deck": {"released": True}, "pdk": {"version": STAMP}}}
        report.update(override)
        return report

    def waivers(self, assembly=None, bare=None, doc=None, digest=None):
        return rd.waiver_problems(
            assembly or ASSEMBLY, bare or BARE, doc or WAIVER_DOC,
            digest or sha256_of(REPO / rd.WAIVERS), PLACED, (assembly or ASSEMBLY)["dbu_um"])

    def test_a_clean_report_passes(self):
        self.assertEqual(rd.report_problems(self.clean(), PIN, STAMP, waived=False), [])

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
            "no waiver file was applied": self.clean(),
            "produced by klt 0.8.0": set_at(self.clean(), "0.8.0", "provenance", "klt_version"),
            "not the tested one": set_at(self.clean(), True, "provenance",
                                         "klayout_version_mismatch"),
            "not a released build": set_at(self.clean(), False, "provenance", "deck", "released"),
            "the PDK is 'other'": set_at(self.clean(), "other", "provenance", "pdk", "version"),
        }
        for text, report in cases.items():
            with self.subTest(text):
                waived = text == "no waiver file was applied"
                problems = rd.report_problems(report, PIN, STAMP, waived=waived)
                self.assertTrue(any(text in problem for problem in problems), problems)

    def test_the_waivers_of_the_committed_reports_pass(self):
        self.assertEqual(self.waivers(), [])

    def test_a_waiver_must_be_one_cell_one_rule_and_a_reason(self):
        def doc(**change):
            entries = copy.deepcopy(WAIVER_DOC["waivers"])
            entries[0].update(change)
            return {"waivers": entries}

        def drop_key(key):
            entries = copy.deepcopy(WAIVER_DOC["waivers"])
            del entries[0][key]
            return {"waivers": entries}

        for text, changed in (
                ("is a glob", doc(rule="poly.*")),
                ("not three non-blank strings", doc(justification="  ")),
                ("not three non-blank strings", doc(extra="x")),
                ("not three non-blank strings", drop_key("justification")),
        ):
            with self.subTest(text):
                self.assertTrue(any(text in problem for problem in self.waivers(doc=changed)))
        twice = {"waivers": WAIVER_DOC["waivers"] + [WAIVER_DOC["waivers"][0]]}
        self.assertTrue(any("duplicate waiver" in problem
                            for problem in self.waivers(doc=twice)))
        self.assertTrue(any("waives nothing" in problem
                            for problem in self.waivers(doc={"waivers": []})))

    def test_a_waiver_that_reaches_no_marker_or_a_marker_with_no_waiver_is_named(self):
        spare = copy.deepcopy(WAIVER_DOC["waivers"]) + [
            {"cell": "nowhere", "rule": "poly.endcap.diff.1", "justification": "x"}]
        self.assertTrue(any("do not name the same (cell, rule) pairs" in problem
                            for problem in self.waivers(doc={"waivers": spare})))
        unused = set_at(ASSEMBLY, [{"cell": "nowhere", "rule": "poly.endcap.diff.1"}],
                        "unused_waivers")
        self.assertTrue(any("matched no marker" in problem for problem in self.waivers(assembly=unused)))
        miscounted = set_at(ASSEMBLY, 157, "waived_count")
        self.assertTrue(any("waived_count disagrees" in problem
                            for problem in self.waivers(assembly=miscounted)))

    def test_a_waived_marker_the_bare_cell_does_not_report_is_named(self):
        dropped = set_at(ASSEMBLY, ASSEMBLY["waived"][1:], "waived")
        dropped["waived_count"] = len(dropped["waived"])
        self.assertTrue(any("1 bare-only, 0 waived-only" in problem
                            for problem in self.waivers(assembly=dropped)))

    def test_a_marker_outside_the_placed_comparator_is_named(self):
        moved = copy.deepcopy(ASSEMBLY)
        odd = next(m for m in moved["waived"] if m["source_cell"] == "GUARDRING__core")
        for key in ("bottom", "top"):
            odd["bbox"][key] -= 1000
        problems = self.waivers(assembly=moved)
        self.assertTrue(any("outside the placed comparator" in problem for problem in problems))
        self.assertTrue(any("1 bare-only, 1 waived-only" in problem for problem in problems))

    def test_the_report_must_pin_the_committed_waiver_file(self):
        other = set_at(ASSEMBLY, {"file": rd.WAIVERS, "content_hash": "sha256:" + "0" * 64},
                       "provenance", "waivers")
        self.assertTrue(any("provenance.waivers is" in problem
                            for problem in self.waivers(assembly=other)))
        self.assertTrue(any("provenance.waivers is" in problem
                            for problem in self.waivers(digest="sha256:" + "0" * 64)))

    def test_the_bare_report_must_be_the_same_cell_deck_and_build(self):
        digest = sha256_of(REPO / rd.COMPARATOR)
        self.assertEqual(rd.bare_problems(BARE, ASSEMBLY, digest), [])
        for text, bare in (
                ("status is 'clean'", set_at(BARE, "clean", "status")),
                ("violation_count disagrees", set_at(BARE, 1, "violation_count")),
                ("truncated", set_at(BARE, True, "violations_truncated")),
                ("nothing was checked", set_at(BARE, True, "coverage", "nothing_checked")),
                ("did not check the committed comparator stream",
                 set_at(BARE, "sha256:other", "provenance", "input", "content_hash")),
                ("klt_version differs", set_at(BARE, "0.8.0", "provenance", "klt_version")),
                ("deck differs", set_at(BARE, {"content_hash": "sha256:other"},
                                        "provenance", "deck")),
                ("klayout_version differs", set_at(BARE, "0.30.12", "provenance", "klayout_version")),
                ("rule_counts differ", set_at(BARE, {}, "rule_counts")),
        ):
            with self.subTest(text):
                self.assertTrue(any(text in problem
                                    for problem in rd.bare_problems(bare, ASSEMBLY, digest)))

    def test_the_native_diagnostic_must_support_the_justifications(self):
        for text, native in (
                ("engine is 'curated'", set_at(NATIVE, "curated", "engine")),
                ("truncated", set_at(NATIVE, True, "violations_truncated")),
                ("did not check the stream", set_at(NATIVE, "sha256:other", "provenance",
                                                    "input", "content_hash")),
        ):
            with self.subTest(text):
                self.assertTrue(any(text in problem
                                    for problem in rd.native_problems(BARE, native)))
        thinner = set_at(NATIVE, [m for m in NATIVE["violations"] if m["rule"] != "m2.5"],
                         "violations")
        self.assertTrue(any("the native deck's m2.5 markers are not the curated " in problem
                            for problem in rd.native_problems(BARE, thinner)))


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

    def test_an_edited_waiver_file_is_named_against_the_report_that_pinned_it(self):
        doc = copy.deepcopy(WAIVER_DOC)
        doc["waivers"][0]["rule"] = "poly.*"
        problems = rd.evidence_problems(self.mirror({rd.WAIVERS: doc}))
        self.assertTrue(any("is a glob, not one rule id" in problem for problem in problems))
        self.assertTrue(any("provenance.waivers is" in problem for problem in problems))

    def test_a_moved_marker_is_named(self):
        assembly = copy.deepcopy(ASSEMBLY)
        odd = next(m for m in assembly["waived"] if m["source_cell"] == "GUARDRING__core")
        for key in ("bottom", "top"):
            odd["bbox"][key] -= 1000
        problems = rd.evidence_problems(self.mirror({ASSEMBLY_REL: assembly}))
        self.assertTrue(any("outside the placed comparator" in problem for problem in problems))

    def test_a_stale_top_pin_is_named(self):
        manifest = copy.deepcopy(MANIFEST)
        manifest["evidence"][rd.TOP.key]["content_hash"] = "sha256:" + "0" * 64
        problems = rd.evidence_problems(self.mirror({rd.MANIFEST: manifest}))
        self.assertIn(f"{rd.TOP.key}: the manifest pin is not the report's input content hash",
                      problems)

    def test_missing_evidence_is_named(self):
        root = self.mirror({})
        (root / BARE_REL).unlink()
        self.assertEqual(rd.evidence_problems(root), [f"cited evidence is missing: {BARE_REL}"])


class RegenerateOnStubs(unittest.TestCase):
    """`regenerate` itself, with `drc` and `resolve_pdk` stubbed: no klt, no PDK."""

    class Passed(Exception):
        pass

    def passed_the_verdict_check(self, *args):
        raise self.Passed

    def run_regenerate(self, *, native, reply):
        import contextlib
        import io
        real = rd.resolve_pdk, rd.drc, rd.klt_pin
        rd.resolve_pdk = lambda klt: []
        rd.klt_pin = self.passed_the_verdict_check  # the first call after that check
        rd.drc = lambda klt, layout, top, *extra: reply(extra)
        err = io.StringIO()
        try:
            with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
                code = rd.regenerate(["klt"], native=native)
        finally:
            rd.resolve_pdk, rd.drc, rd.klt_pin = real
        return code, err.getvalue()

    def test_the_default_mode_has_no_native_slot_to_demand_a_verdict_of(self):
        with self.assertRaises(self.Passed):
            self.run_regenerate(native=False, reply=lambda extra: {"status": "clean"})

    def test_native_mode_demands_the_native_verdict_too(self):
        def reply(extra):
            return {} if "--engine" in extra else {"status": "clean"}
        code, err = self.run_regenerate(native=True, reply=reply)
        self.assertEqual(code, 1)
        self.assertIn("the native run wrote no verdict", err)

    def test_a_missing_verdict_in_any_deck_run_stops_before_any_gate(self):
        code, err = self.run_regenerate(native=False, reply=lambda extra: {"error": "boom"})
        self.assertEqual(code, 1)
        self.assertIn("the bare run wrote no verdict", err)


class WhichFiles(unittest.TestCase):
    def test_the_bare_and_native_reports_belong_to_the_cited_assembly_run(self):
        self.assertEqual((BARE_REL, NATIVE_REL),
                         ("layout/analog/drc-comparator-20261209T030003Z.report.json",
                          "layout/analog/drc-comparator-native-20261209T030003Z.report.json"))
        self.assertEqual(rd.timestamp_of(DIGITAL_REL), "20261209T030003Z")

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
                f"layout/analog/drc-comparator-{stamp}.report.json",
                f"layout/digital/drc-decimator-{stamp}.report.json"))
            manifest["evidence"][rd.TOP.key] = {"file": f"layout/top/drc-adc_top-{stamp}.report.json"}
            (root / rd.MANIFEST).write_text(json.dumps(manifest))
            self.assertEqual(rd.committed_reports(root)[-1],
                             f"layout/top/drc-adc_top-{stamp}.report.json")


if __name__ == "__main__":
    unittest.main()
