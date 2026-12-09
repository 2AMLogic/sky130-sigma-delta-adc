"""Tests for the analog partition's ERC supply evidence and its driver (issue #39). Run:

    python3 -I -m unittest discover -s layout/analog -p 'test_*.py'

``run_erc.py`` checks ``layout/analog/modulator.gds`` with the ``klt erc``
supply spec ``erc_request.json`` and commits the report as the analog half of
T1 item 11.  The analysis itself is klt's, run when the driver regenerates
the report and again under ``--check``/``--rerun``.  What this module pins,
with no ``klt`` and no PDK, is what a silent drift would corrupt:

- the spec declares the block's two rails, a stackup of layers the stream
  draws, and two ties whose substrate regions are the floorplan record's;
- the committed report is ``clean``: one island per declared supply, every
  tie checked, nothing skipped or ruled inapplicable, and its layout, spec and
  deck hashes are the committed stream's, the committed spec's and the deck
  the partition's LVS evidence names;
- the manifest and the verdict of record cite that report and the LVS report
  for item 11, whose analog row reads ``met``;
- the driver's gates and its controls, on fixtures.
"""
import hashlib
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(HERE))

from layout_test_common import load_generator  # noqa: E402

er = load_generator("run_erc.py")

SPEC = json.loads((HERE / "erc_request.json").read_text())
REPORT = json.loads((HERE / "erc-modulator.report.json").read_text())
SUMMARY = json.loads((HERE / "route-summary.json").read_text())
RING_CHECK = json.loads((HERE / "ring-check.report.json").read_text())
LVS = json.loads((HERE / "lvs-modulator.report.json").read_text())
MANIFEST = json.loads((REPO / "manifests/sky130-sigma-delta-adc.json").read_text())
VERDICT = json.loads((REPO / "manifests/sky130-sigma-delta-adc.signoff.json").read_text())
PIN = (REPO / ".github/klt-version").read_text().strip()
RING_WIDTH = RING_CHECK["guard_ring"]["params"]["ring_width_um"]

STREAM = er.gds_shapes.read_layout(HERE / "modulator.gds")
DRAWN = {(layer, datatype) for layer, datatype, *_ in er.gds_shapes.flatten(STREAM, er.TOP)}
DRAWN |= {(layer, datatype) for layer, datatype, *_ in er.gds_shapes.labels(STREAM, er.TOP)}
TEXTS = [text for _, _, text, _, _ in er.gds_shapes.labels(STREAM, er.TOP)]

RAILS = ["vdda", "vssa"]
COMPARATOR_NAMES = {"VDD": "vdda", "GND": "vssa"}
STACKUP = [
    {"name": "poly", "layer": "66/20", "role": "gate", "active_layer": "65/20"},
    {"name": "li1", "layer": "67/20"},
    {"name": "met1", "layer": "68/20", "label_layer": "68/5"},
    {"name": "met2", "layer": "69/20"},
    {"name": "met3", "layer": "70/20"},
    {"name": "met4", "layer": "71/20"},
]
VIAS = [
    {"name": "licon1", "layer": "66/44", "between": ["poly", "li1"]},
    {"name": "mcon", "layer": "67/44", "between": ["li1", "met1"]},
    {"name": "via1", "layer": "68/44", "between": ["met1", "met2"]},
    {"name": "via2", "layer": "69/44", "between": ["met2", "met3"]},
    {"name": "via3", "layer": "70/44", "between": ["met3", "met4"]},
]
NWELL_TIE = "nwell_vdda"
SUBSTRATE_TIE = "substrate_vssa"
TIE_ID = 'erc.missing_tie:["{}"]'
NWELLS = 15
REGIONS = 6
CHECKED = [
    TIE_ID.format(NWELL_TIE),
    TIE_ID.format(SUBSTRATE_TIE),
    'erc.net_connectivity:["vdda"]',
    'erc.net_connectivity:["vssa"]',
    "erc.supply_short",
    "erc.supply_short.substrate",
]
CARVED = {
    ("res_high_po", "poly"): 19.1625,
    ("res_xhigh_po", "poly"): 490.0,
    ("sky130_fd_pr__model__cap_mim", None): 0.0,
    ("sky130_fd_pr__model__cap_mim", "via3"): 0.72,
}
SHORT, LOST_SHORT, UNCONNECTED, UNLABELLED, TIE = (
    "erc.supply_short", "erc.expected_short_missing", "erc.unconnected_net",
    "erc.unlabelled_conductor", "erc.missing_tie")
ROUTING = ["li1", "met1", "met2", "met3", "met4"]
CONTROL_NAMES = [
    "comparator-rails-joined", "comparator-rails-crossed", "comparator-rails-undeclared",
    "phantom-digital-rail", "island-count", "nwell-on-vssa", "substrate-on-vdda",
    "empty-substrate-region", "trunk-cut", "rail-cut", "roles-claimed", "bare-tap",
    "no-deck"]
REGION_DRIFT = (f"{SUBSTRATE_TIE}'s asserted regions are not the floorplan record's "
                "(route-summary.json cells and ring-check.report.json guard ring)")


def sha256_of(path):
    return hashlib.sha256(pathlib.Path(path).read_bytes()).hexdigest()


def verdict_row(item, partition):
    return next(i for i in VERDICT["items"]
                if i["id"] == item and i["partition"] == partition)


def tie(spec, name):
    return next(t for t in spec["ties"] if t["name"] == name)


class TheSpec(unittest.TestCase):
    def test_the_supplies_are_the_block_s_two_rails(self):
        self.assertEqual(SPEC["nets"], [{"name": rail, "kind": "supply"} for rail in RAILS])

    def test_the_comparator_s_names_for_the_rails_are_labels_but_not_declared(self):
        for name in COMPARATOR_NAMES:
            self.assertIn(name, TEXTS)
            self.assertNotIn(name, [net["name"] for net in SPEC["nets"]])
        comment = json.dumps(SPEC["_comment"])
        self.assertIn("lvs_supply_unproven", comment)
        self.assertIn("2AMLogic/klayout-tools#9563", comment)
        self.assertIn("roles-claimed", comment)

    def test_the_stackup_is_the_conductor_stack_the_stream_draws(self):
        self.assertEqual(SPEC["stackup"], STACKUP)
        self.assertEqual(SPEC["vias"], VIAS)
        self.assertLessEqual(set(er.declared_layers(SPEC)), DRAWN)
        for above_met4 in ((71, 44), (72, 20)):
            self.assertNotIn(above_met4, DRAWN)

    def test_the_spec_still_describes_the_committed_layout(self):
        self.assertEqual(er.spec_drift(), [])

    def test_the_stream_labels_no_digital_rail(self):
        for rail in RAILS:
            self.assertIn(rail, TEXTS)
        self.assertEqual({t for t in TEXTS if t.upper() in ("VDDD", "VSSD", "VPWR", "VGND")}, set())

    def test_the_n_wells_are_declared_against_vdda(self):
        self.assertEqual(tie(SPEC, NWELL_TIE), {
            "name": NWELL_TIE, "well_layer": "64/20", "tap_layer": "65/44",
            "tap_is_dedicated": True, "connect_to": "li1", "through": "licon1", "net": "vdda"})

    def test_the_substrate_is_asserted_region_by_region_against_vssa(self):
        substrate = tie(SPEC, SUBSTRATE_TIE)
        self.assertEqual({k: v for k, v in substrate.items() if k != "well_boxes"}, {
            "name": SUBSTRATE_TIE, "well_layer": None, "tap_layer": "65/44",
            "tap_excludes": ["64/20"], "tap_is_dedicated": True, "connect_to": "li1",
            "through": "licon1", "net": "vssa"})
        self.assertEqual(substrate["well_boxes"], er.substrate_regions(SUMMARY, RING_WIDTH))

    def test_no_deep_n_well_is_drawn_so_none_is_declared(self):
        self.assertNotIn((64, 18), DRAWN)
        self.assertEqual([t["name"] for t in SPEC["ties"]], [NWELL_TIE, SUBSTRATE_TIE])
        for entry in SPEC["ties"]:
            self.assertNotIn("isolation_boxes", entry)
        self.assertNotIn("common_native_substrate", SPEC)

    def test_the_regions_are_the_five_cells_and_the_ring_s_four_bars(self):
        cells = [[c["bbox_um"][k] for k in ("x0", "y0", "x1", "y1")] for c in SUMMARY["cells"].values()]
        boxes = er.substrate_regions(SUMMARY, RING_WIDTH)
        self.assertEqual(len(cells), REGIONS - 1)
        self.assertEqual(boxes, cells + [
            [2.83, 13.38, 4.83, 760.02], [529.94, 13.38, 531.94, 760.02],
            [2.83, 758.02, 531.94, 760.02], [2.83, 13.38, 531.94, 15.38]])
        inner = RING_CHECK["guard_ring"]["inner_um"]
        self.assertEqual((boxes[-4][2], boxes[-3][0], boxes[-2][1], boxes[-1][3]),
                         (inner[0], inner[2], inner[3], inner[1]))


class TheReport(unittest.TestCase):
    def test_the_verdict_is_clean(self):
        self.assertEqual(er.report_problems(REPORT), [])
        self.assertEqual((REPORT["erc_status"], REPORT["erc_finding_count"], REPORT["erc_findings"]),
                         ("clean", 0, []))
        self.assertEqual(REPORT["status"], "not_checked")

    def test_antenna_tables_are_omitted_and_nothing_else(self):
        self.assertEqual((REPORT["antenna_tables_omitted"], REPORT["findings_only"], REPORT["pdk"]),
                         (True, False, None))
        self.assertEqual(REPORT["gates"], [])
        self.assertGreater(REPORT["gate_count"], 0)
        self.assertNotIn("compact", REPORT)

    def test_the_report_pins_the_stream_and_the_spec(self):
        stream = "sha256:" + sha256_of(HERE / "modulator.gds")
        self.assertEqual(REPORT["file"], {"path": "layout/analog/modulator.gds", "scope": "repo"})
        self.assertEqual(REPORT["provenance"]["input"], {"content_hash": stream, "role": "layout"})
        self.assertEqual(REPORT["spec"], "erc_request.json")
        self.assertEqual(REPORT["provenance"]["spec"],
                         {"content_hash": "sha256:" + sha256_of(HERE / "erc_request.json")})
        self.assertEqual((REPORT["top"], REPORT["gate_role"]), (er.TOP, "poly"))

    def test_the_build_is_the_pinned_klt_and_the_partitions_deck(self):
        prov = REPORT["provenance"]
        self.assertEqual((prov["klt_version"], prov["klt_reinstall_spec"]),
                         (PIN, f"klayout-tools=={PIN}"))
        self.assertEqual(prov["deck"], LVS["provenance"]["deck"])
        self.assertEqual(prov["deck"]["name"], er.DECK)

    def test_each_rail_resolves_to_one_island(self):
        self.assertEqual([(n["name"], n["matched_islands"], n["expected_islands"]) for n in REPORT["nets"]],
                         [(rail, 1, 1) for rail in RAILS])
        for net in REPORT["nets"]:
            self.assertEqual(net["roles"], [])
            for key in ("unlabelled_islands", "unlabelled_area_um2", "unlabelled_bbox",
                        "unlabelled_allowed_islands"):
                self.assertIsNone(net[key], (net["name"], key))
        self.assertEqual(REPORT["provenance"]["label_layers"],
                         [{"name": "met1", "label_layer": "68/5", "label_text_count": len(TEXTS)}])

    def test_every_tie_was_checked_and_nothing_was_skipped(self):
        cov = REPORT["erc_coverage"]
        self.assertEqual([c for c in cov["checked"] if not c.startswith("erc.floating_gate")], CHECKED)
        self.assertEqual(sum(c.startswith("erc.floating_gate") for c in cov["checked"]),
                         REPORT["gate_count"])
        for key in ("skipped", "inapplicable", "unknown"):
            self.assertEqual(cov[key], [], key)
        self.assertEqual((cov["nothing_checked"], cov["missing_tie_checked"]), (False, True))
        self.assertEqual(cov["checked_by_assertion"], [])
        self.assertEqual(cov["checked_by_well_assertion"], [TIE_ID.format(SUBSTRATE_TIE)])
        self.assertIsNone(REPORT["ties_disclosure"])

    def test_the_stackup_covers_every_conducting_layer_the_stream_draws(self):
        self.assertEqual(REPORT["erc_coverage"]["layers_in_stream_without_declaration"], [])

    def test_the_substrate_assertion_spans_every_drawn_tap(self):
        self.assertEqual(REPORT["erc_coverage"]["well_assertion_coverage"], [{
            "id": TIE_ID.format(SUBSTRATE_TIE), "tap_layer": "65/44", "drawn_tap_area_um2": 7099.28,
            "uncovered_tap_area_um2": 0.0, "uncovered_tap_fraction": 0.0,
            "extent_uncovered_fraction": 0.164208}])

    def test_every_body_is_tied_to_exactly_one_rail(self):
        bodies = REPORT["provenance"]["substrate_bodies"]
        self.assertEqual([b for b in bodies if b["kind"] == "substrate"],
                         [{"kind": "substrate", "id": "vsubs", "ties": [SUBSTRATE_TIE]}])
        wells = [b for b in bodies if b["kind"] == "well"]
        self.assertEqual(len(wells), NWELLS)
        self.assertEqual({tuple(b["ties"]) for b in wells}, {(NWELL_TIE,)})
        self.assertEqual(len(bodies), NWELLS + 1)

    def test_the_deck_carved_the_device_bodies_out_of_the_wire_graph(self):
        devices = REPORT["provenance"]["devices"]
        self.assertEqual({(d["name"], d["on"]): d["body_area_um2"] for d in devices}, CARVED)
        self.assertEqual({d["source"] for d in devices}, {"deck"})
        self.assertTrue(all(d["superseded_by"] is None for d in devices))

    def test_the_report_names_no_host_path(self):
        text = (HERE / "erc-modulator.report.json").read_text()
        for leak in ("/home/", "/tmp/", "/Users/", ".loom/"):
            self.assertNotIn(leak, text)


class TheClaim(unittest.TestCase):
    def test_the_manifest_and_the_verdict_cite_the_reports_for_item11(self):
        stream = "sha256:" + sha256_of(HERE / "modulator.gds")
        erc = {"file": "layout/analog/erc-modulator.report.json", "content_hash": stream}
        lvs = {"file": "layout/analog/lvs-modulator.report.json", "content_hash": stream}
        self.assertEqual(MANIFEST["evidence"]["11.analog"], [erc, lvs])
        self.assertEqual(MANIFEST["evidence"]["4.analog"], lvs)
        row = verdict_row(11, "analog")
        self.assertEqual((row["status"], row["reason"]), ("met", None))
        citation = row["citation"]
        self.assertEqual({k: citation[k] for k in ("file", "kind", "check_status", "content_hash",
                                                   "input_verified")},
                         {"file": erc["file"], "kind": "erc", "check_status": "not_checked",
                          "content_hash": stream, "input_verified": True})
        self.assertEqual([(p["file"], p["kind"], p["check_status"]) for p in citation["parts"]],
                         [(erc["file"], "erc", "not_checked"), (lvs["file"], "lvs", "match")])

    def test_the_verdict_quotes_what_the_erc_run_proved(self):
        power = verdict_row(11, "analog")["citation"]["power_delivery"]
        self.assertEqual(power, {
            "partition_kind": "analog", "supply_nets": RAILS, "pdn": False, "strap_layers": [],
            "tapcell_master": None, "power_connectivity_status": "unchecked",
            "ties_checked_by_assertion": [],
            "ties_checked_by_well_assertion": [TIE_ID.format(SUBSTRATE_TIE)],
            "supply_unlabelled_islands": {},
            "substrate_continuity": {"checked": True, "by_assertion": False}})

    def test_item11_reads_met_in_both_partitions(self):
        for partition in ("analog", "digital"):
            self.assertEqual(verdict_row(11, partition)["status"], "met", partition)
        self.assertEqual(VERDICT["build"]["version"], PIN)
        met = sum(i["status"] == "met" for i in VERDICT["items"])
        self.assertEqual(VERDICT["t1_met_count"], met)
        self.assertNotIn(11, {i["id"] for i in VERDICT["items"] if i["status"] == "unmet"})

    def test_the_lvs_half_is_a_match_that_pairs_both_rails(self):
        self.assertEqual((LVS["status"], LVS["error_count"]), ("match", 0))
        pairs = {(r["layout"], r["reference"]) for r in LVS["net_correspondence"] if r["pin"]}
        self.assertLessEqual({("vdda", "VDDA"), ("vssa", "VSSA")}, pairs)


class TheDriver(unittest.TestCase):
    def test_report_problems_names_what_is_not_a_clean_supply_verdict(self):
        self.assertEqual(er.report_problems({}), ["erc_status is None"])
        faithful = {"erc_status": "clean", "erc_finding_count": 0, "erc_findings": [],
                    "erc_coverage": {"skipped": [], "inapplicable": [],
                                     "layers_in_stream_without_declaration": []},
                    "nets": [{"name": "vdda", "matched_islands": 1, "expected_islands": 1}]}
        self.assertEqual(er.report_problems(faithful), [])
        violations = dict(faithful, erc_status="violations", erc_finding_count=2, erc_findings=[
            {"rule": SHORT, "net": "VDD", "other_net": "vdda", "layer": None},
            {"rule": TIE, "net": "vssa", "other_net": None, "layer": SUBSTRATE_TIE}])
        self.assertEqual(er.report_problems(violations),
                         ["erc_status is 'violations'", "2 finding(s): erc.missing_tie, erc.supply_short"])
        entry = {"id": TIE_ID.format(NWELL_TIE), "reason": "r"}
        partial = dict(faithful, erc_status="clean_partial")
        partial["erc_coverage"] = dict(faithful["erc_coverage"], skipped=[entry])
        self.assertEqual(er.report_problems(partial),
                         ["erc_status is 'clean_partial'", "erc_coverage.skipped names 1 entry"])
        partial = dict(faithful)
        partial["erc_coverage"] = dict(faithful["erc_coverage"], inapplicable=[entry, entry])
        self.assertEqual(er.report_problems(partial), ["erc_coverage.inapplicable names 2 entries"])
        narrow = dict(faithful)
        narrow["erc_coverage"] = dict(faithful["erc_coverage"],
                                      layers_in_stream_without_declaration=["70/44"])
        self.assertEqual(er.report_problems(narrow),
                         ["drawn conducting layers the spec does not declare: 70/44"])
        split = dict(faithful, nets=[{"name": "vdda", "matched_islands": 5, "expected_islands": 1}])
        self.assertEqual(er.report_problems(split), ["'vdda' resolves to 5 island(s), expected 1"])

    def test_finding_counts_are_keyed_by_rule_and_the_nets_it_names(self):
        findings = [{"rule": TIE, "net": "vdda", "other_net": None, "layer": NWELL_TIE},
                    {"rule": TIE, "net": "vdda", "other_net": None, "layer": NWELL_TIE,
                     "description": "second well"},
                    {"rule": SHORT, "net": "VDD", "other_net": "vdda", "layer": None}]
        self.assertEqual(er.finding_counts({"erc_findings": findings}), {
            (TIE, "vdda", None, NWELL_TIE): 2, (SHORT, "VDD", "vdda", None): 1})
        self.assertEqual(er.finding_counts({}), {})

    def test_the_controls_are_the_corruptions_their_names_say(self):
        by_name = {c.name: c for c in er.CONTROLS}
        self.assertEqual(list(by_name), CONTROL_NAMES)
        committed = json.loads((HERE / "erc_request.json").read_text())
        corrupted = {name: er.mutated(committed, control) for name, control in by_name.items()}
        self.assertEqual(SPEC, committed)
        for name, spec in corrupted.items():
            if name != "no-deck":
                self.assertNotEqual(spec, committed, name)
            else:
                self.assertEqual(spec, committed)
        self.assertEqual(corrupted["comparator-rails-joined"]["nets"], [
            *committed["nets"], {"name": "VDD", "kind": "supply", "same_net_as": "vdda"},
            {"name": "GND", "kind": "supply", "same_net_as": "vssa"}])
        self.assertEqual([n["same_net_as"] for n in corrupted["comparator-rails-crossed"]["nets"][2:]],
                         ["vssa", "vssa"])
        self.assertEqual(corrupted["comparator-rails-undeclared"]["nets"][2:],
                         [{"name": "VDD", "kind": "supply"}, {"name": "GND", "kind": "supply"}])
        self.assertEqual(corrupted["phantom-digital-rail"]["nets"][-1],
                         {"name": "VDDD", "kind": "supply"})
        self.assertEqual(corrupted["island-count"]["nets"][0],
                         {"name": "vdda", "kind": "supply", "islands": 2})
        self.assertEqual([[t["net"] for t in corrupted[n]["ties"]]
                          for n in ("nwell-on-vssa", "substrate-on-vdda")],
                         [["vssa", "vssa"], ["vdda", "vdda"]])
        boxes = tie(corrupted["empty-substrate-region"], SUBSTRATE_TIE)["well_boxes"]
        self.assertEqual(boxes[:-1], tie(committed, SUBSTRATE_TIE)["well_boxes"])
        self.assertEqual(len(boxes), REGIONS + 4)
        for name, gone in (("trunk-cut", "via3"), ("rail-cut", "mcon")):
            self.assertIn(gone, [v["name"] for v in committed["vias"]])
            self.assertEqual([v["name"] for v in corrupted[name]["vias"]],
                             [v["name"] for v in committed["vias"] if v["name"] != gone])
        self.assertEqual(corrupted["roles-claimed"]["nets"],
                         [{"name": rail, "kind": "supply", "roles": ROUTING} for rail in RAILS])
        nwell = tie(corrupted["bare-tap"], NWELL_TIE)
        self.assertNotIn("tap_is_dedicated", nwell)
        self.assertEqual(tie(corrupted["bare-tap"], SUBSTRATE_TIE), tie(committed, SUBSTRATE_TIE))
        for name in ("comparator-rails-joined", "comparator-rails-crossed",
                     "comparator-rails-undeclared", "phantom-digital-rail", "island-count"):
            self.assertEqual({k: v for k, v in corrupted[name].items() if k != "nets"},
                             {k: v for k, v in committed.items() if k != "nets"}, name)

    def test_each_control_expects_klt_to_answer_differently(self):
        for control in er.CONTROLS:
            self.assertIn(control.status, ("violations", "clean_partial", "clean"))
            self.assertEqual(control.status == "clean_partial", bool(control.skipped), control.name)
            self.assertEqual(control.status == "clean",
                             not (control.findings or control.skipped), control.name)
            for rule, net, other, layer in control.findings:
                self.assertIn(rule, (SHORT, LOST_SHORT, UNCONNECTED, UNLABELLED, TIE),
                              control.name)
                self.assertIn(net, [*RAILS, *COMPARATOR_NAMES, "VDDD"], control.name)
                self.assertIn(layer, (None, "met3", NWELL_TIE, SUBSTRATE_TIE), control.name)
            self.assertTrue(all(count > 0 for count in control.findings.values()), control.name)
            self.assertTrue(er.control_problems(control, REPORT), control.name)
        self.assertEqual([c.name for c in er.CONTROLS if c.status == "clean"],
                         ["comparator-rails-joined", "no-deck"])
        self.assertEqual([c.name for c in er.CONTROLS if not c.deck], ["no-deck"])
        claimed = next(c for c in er.CONTROLS if c.name == "roles-claimed")
        self.assertEqual(claimed.unlabelled, {"vdda": er.UNLABELLED_NETS, "vssa": er.UNLABELLED_NETS})
        self.assertEqual(er.UNLABELLED_NETS,
                         json.loads((HERE / "extract-device-count.json").read_text())
                         ["label_groups"]["unlabelled_nets"]["extracted"])

    def test_a_control_is_judged_on_its_own_expectations(self):
        for control in er.CONTROLS:
            report = {"erc_status": control.status, "erc_findings": [
                {"rule": rule, "net": net, "other_net": other, "layer": layer,
                 "description": control.mention or ""}
                for (rule, net, other, layer), count in control.findings.items()
                for _ in range(count)]}
            report["erc_coverage"] = {
                "skipped": [{"id": i, "reason": "r"} for i in control.skipped],
                "inapplicable": [{"id": i, "reason": "r"} for i in control.inapplicable]}
            report["nets"] = [{"name": name, "matched_islands": count}
                              for name, count in control.islands.items()]
            report["nets"] += [{"name": name, "unlabelled_islands": count}
                               for name, count in control.unlabelled.items()]
            self.assertEqual(er.control_problems(control, report), [], control.name)
            lacking = json.loads(json.dumps(report))
            if control.findings:
                lacking["erc_findings"].pop()
            elif control.islands:
                lacking["nets"].pop()
            elif control.unlabelled:
                lacking["nets"][0]["unlabelled_islands"] = 0
            else:
                for key in ("skipped", "inapplicable"):
                    lacking["erc_coverage"][key] = [e for e in lacking["erc_coverage"][key]
                                                    if e["id"] not in control.skipped
                                                    and e["id"] not in control.inapplicable]
            self.assertTrue(er.control_problems(control, lacking), control.name)
            other = "violations" if control.status == "clean" else "clean"
            self.assertTrue(er.control_problems(control, dict(report, erc_status=other)),
                            control.name)
            self.assertEqual(er.control_problems(control, None), ["no report"])
        region = next(c for c in er.CONTROLS if c.name == "empty-substrate-region")
        unmentioned = {"erc_status": region.status, "erc_findings": [
            {"rule": TIE, "net": "vssa", "other_net": None, "layer": SUBSTRATE_TIE,
             "description": "well/tub tap is not connected to declared net 'vssa'"}]}
        self.assertEqual(er.control_problems(region, unmentioned),
                         [f"no finding mentions {region.mention!r}"])

    def test_dropping_a_via_that_is_not_declared_is_an_error(self):
        spec = json.loads(json.dumps(SPEC))
        with self.assertRaises(RuntimeError):
            er._drop_via(spec, "via4")
        self.assertEqual(spec, SPEC)

    def test_spec_drift_names_a_spec_that_no_longer_describes_the_layout(self):
        self.assertEqual(er.spec_drift(), [])
        spec = json.loads(json.dumps(SPEC))
        spec["vias"][4]["layer"] = "71/44"
        spec["nets"].append({"name": "VSSD", "kind": "supply"})
        tie(spec, SUBSTRATE_TIE)["well_boxes"][0][0] += 1.0
        with tempfile.TemporaryDirectory() as scratch:
            path = pathlib.Path(scratch) / "spec.json"
            path.write_text(json.dumps(spec))
            self.assertEqual(er.spec_drift(spec_path=path), [
                "declared layer(s) the stream does not draw: 71/44",
                "declared net(s) the stream does not label: VSSD",
                REGION_DRIFT])
            moved = json.loads(json.dumps(SUMMARY))
            moved["cells"]["latch"]["bbox_um"]["x0"] += 0.5
            summary = pathlib.Path(scratch) / "summary.json"
            summary.write_text(json.dumps(moved))
            self.assertEqual(er.spec_drift(summary_path=summary), [REGION_DRIFT])
            path.write_text("{not json")
            self.assertTrue(er.spec_drift(spec_path=path)[0].startswith(f"{path} cannot be read"))

    def test_the_entry_point_runs_this_driver(self):
        completed = subprocess.run([str(HERE / "run_erc.sh"), "--help"], text=True,
                                   capture_output=True)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertIn("--negative-controls", completed.stdout)


if __name__ == "__main__":
    unittest.main()
