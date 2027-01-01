"""Tests for the assembled ADC top's generator (issue #122). Run:

    python3 -I -m unittest discover -s layout -p 'test_*.py'

``top/gen_adc_top.py`` is the single source of ``layout/top/adc_top.gds``:
it pins the two partition streams, derives the whole crossing from what they
label, composes them with ``klt gen-compose``, and grades the result with
``klt drc`` and ``klt components``.  The klt-backed grades are the
generator's own, run when it regenerates and re-bound under ``--check``.
What this module pins, with no PDK and no ``klt``, is what a silent drift
would corrupt:

- the sha256 pins on both partition streams (the decimator's is the one the
  issue names), and that the anchors the plan derives are #29's own record;
- the plan: the decimator south at the reserved separation, each crossing
  leaving its pad straight down and landing on its stub, nothing drawn
  inside the digital die, the shield around the bitstream and clear of the
  clock, and the pre-draw clearance check passing and refusing a bad plan;
- the two report grades on the committed reports and on reports corrupted
  the way a real fault would read (a merged rail, a missing rail, a broken
  crossing, an untied shield, a violation at the crossing);
- the committed stream and summary against the plan, the README and the
  decision record.

The committed streams and evidence are read, never written.  This module
sits in ``layout/`` rather than beside its generator because
``unittest discover -s layout`` collects ``layout/test_*.py`` alone, and a
new discovery entry would mean editing the attested gate script.
"""
import contextlib
import copy
import io
import hashlib
import json
import pathlib
import re
import sys
import tempfile
import unittest
from unittest import mock

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parent
sys.path.insert(0, str(HERE / "analog"))

from layout_test_common import load_generator  # noqa: E402

gt = load_generator("../top/gen_adc_top.py")
TOP = HERE / "top"
CRITERION_DECIMATOR_SHA = "4b25ab4eca513fab42cb2eef78d0f6cb16fc7cf2ad338038c5e67d5efd25ce2e"
DECISION = "spec/decisions/DR-015-domain-crossing.md"

INS = gt.read_inputs()
PLAN = gt.make_plan(INS)
CLEAR = gt.check_clear(PLAN, INS)
SUMMARY = json.loads((TOP / "assembly.json").read_text())
DRC = json.loads((TOP / "drc.report.json").read_text())
COMPONENTS = json.loads((TOP / "components.report.json").read_text())
CONTROL_PATH = TOP / "components.negative-control.report.json"
MODULATOR_SUMMARY = json.loads((HERE / "analog" / "route-summary.json").read_text())


def sha256_of(path):
    return hashlib.sha256(pathlib.Path(path).read_bytes()).hexdigest()


def shapes_on(net, layer):
    return [b for n, l, b in PLAN["drawing"].shapes if n == net and l == layer]


def gap(a, b):
    """How far two axis-aligned boxes are apart (0 when they touch)."""
    return max(0.0, max(b[0] - a[2], a[0] - b[2]), max(b[1] - a[3], a[1] - b[3]))


def overlaps(a, b):
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def component(report, cid):
    return next(c for c in report["components"] if c["id"] == cid)


def probe(report, name):
    return next(p for p in report["probes"] if p["name"] == name)


def bbox_violation(rule, x, y):
    return {"rule": rule, "bbox": {"left": round(x * 1000), "bottom": round(y * 1000),
                                   "right": round(x * 1000) + 300, "top": round(y * 1000) + 300}}


class Reproduction(unittest.TestCase):
    def test_check_compares_the_selected_digest_offline(self):
        stored = {gt.COMMITTED_STREAM: {"sha256": hashlib.sha256(b"top").hexdigest()}}
        for entries, old in (({}, b"top"), (stored, None), (stored, b"tox")):
            for fresh, expected in ((b"top", 0), (b"tox", 1)):
                with self.subTest(old=old, fresh=fresh), tempfile.TemporaryDirectory() as work:
                    repo = pathlib.Path(work)
                    target = repo / gt.COMMITTED_STREAM
                    target.parent.mkdir(parents=True)
                    if old:
                        target.write_bytes(old)

                    def regenerate(_cmd, _pdk, out, **kwargs):
                        (out / target.name).write_bytes(fresh)
                        return {}

                    with (mock.patch.object(gt, "REPO", repo),
                          mock.patch.object(gt, "HERE", target.parent),
                          mock.patch.object(gt.store, "selected", return_value=entries),
                          mock.patch.object(gt.store, "fetch", side_effect=AssertionError("store access")),
                          mock.patch.object(gt, "resolve_klt", return_value=(["klt"], "fixture")),
                          mock.patch.object(gt, "flow", side_effect=regenerate),
                          mock.patch.object(gt, "verify_evidence", return_value=[]) as verify,
                          mock.patch.object(sys, "argv", ["gen_adc_top.py", "--check"]),
                          contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO())):
                        self.assertEqual(gt.main(), expected)
                        self.assertEqual(verify.call_count, int(expected == 0))
                    self.assertEqual(target.read_bytes() if target.exists() else None, old)


class Inputs(unittest.TestCase):
    def test_both_partition_streams_hash_to_their_pins(self):
        self.assertEqual(sha256_of(REPO / gt.MODULATOR["file"]), gt.MODULATOR["sha256"])
        self.assertEqual(sha256_of(REPO / gt.DECIMATOR["file"]), gt.DECIMATOR["sha256"])

    def test_the_decimator_pin_is_the_one_the_issue_names(self):
        self.assertEqual(gt.DECIMATOR["sha256"], CRITERION_DECIMATOR_SHA)

    def test_a_moved_input_fails_loudly(self):
        with self.assertRaisesRegex(RuntimeError, "has sha256"):
            gt.pinned(REPO / gt.MODULATOR["file"], "0" * 64, "modulator stream")

    def test_the_modulator_anchors_are_29_own_record(self):
        pins = MODULATOR_SUMMARY["pins"]
        for net in ("bs", "clk"):
            self.assertEqual(INS["modulator"][net]["xy"], [pins[net]["x_um"], pins[net]["y_um"]])
            self.assertEqual(pins[net]["edge"], "south")
        self.assertEqual(INS["modulator"]["outline"],
                         [MODULATOR_SUMMARY["guard_ring"]["bbox_um"][k] for k in ("x0", "y0", "x1", "y1")])
        self.assertEqual(MODULATOR_SUMMARY["floorplan_um"]["decimator_side"], "south")

    def test_the_decimator_anchors_are_read_at_its_die_edge(self):
        dec = INS["decimator"]
        self.assertEqual(dec["die"], [0.0, 0.0, 360.22, 360.22])
        for name in ("din", "clk"):
            stub = dec[name]["stub"]
            self.assertEqual(stub[0], dec["die"][0])
            self.assertTrue(stub[0] <= dec[name]["xy"][0] <= stub[2])
            self.assertIn(stub, dec[name]["metal"])
            self.assertGreater(len(dec[name]["metal"]), 1)


class Plan(unittest.TestCase):
    def test_the_decimator_is_south_at_the_reserved_separation(self):
        mod, dec = PLAN["modulator"], PLAN["decimator"]
        self.assertEqual(mod["origin"], [0.0, 0.0])
        self.assertEqual(dec["orientation"], "mirror_x")
        self.assertEqual(gt.SEPARATION_UM, 20.0)
        self.assertEqual(PLAN["separation_um"], 20.0)
        self.assertAlmostEqual(dec["die"][3], mod["outline"][1] - gt.SEPARATION_UM, places=6)
        self.assertLess(dec["die"][3], mod["outline"][1])
        self.assertGreater(dec["die"][2], mod["outline"][0])
        self.assertLess(dec["die"][2], mod["outline"][2])
        self.assertGreater(dec["die"][0], mod["outline"][0])

    def test_each_crossing_leaves_its_pad_straight_down_and_lands_on_its_stub(self):
        for net, pin in (("bs", "din"), ("clk", "clk")):
            pad, (px, py) = PLAN["pads"][net], PLAN["pins"][pin]
            column, = shapes_on(net, gt.L_MET4)
            self.assertEqual([column[0], column[2]], pad["met4_x"])
            self.assertEqual(column[3], pad["xy"][1])
            self.assertEqual(column[1], py - gt.W_UM / 2)
            cut, = shapes_on(net, gt.L_VIA3)
            self.assertAlmostEqual((cut[0] + cut[2]) / 2, pad["xy"][0], places=6)
            self.assertAlmostEqual((cut[1] + cut[3]) / 2, py, places=6)
            reach, landing = sorted(shapes_on(net, gt.L_MET3), key=lambda s: s[0])
            self.assertEqual(landing, [column[0], column[1], column[2], round(py + gt.W_UM / 2, 6)])
            self.assertEqual(reach[0], PLAN["decimator"]["origin"][0] - gt.STUB_OVERLAP_UM)
            self.assertEqual([reach[1], reach[3]], [landing[1], landing[3]])
            self.assertEqual(reach[2], column[2])
            self.assertEqual(gap(reach, PLAN["stubs"][pin]), 0.0)
            self.assertGreaterEqual(PLAN["decimator"]["origin"][0] - PLAN["stubs"][pin][0], gt.STUB_OVERLAP_UM)
            self.assertEqual(px, PLAN["decimator"]["origin"][0] - INS["decimator"][pin]["xy"][0])

    def test_the_two_crossings_and_the_shield_never_touch_on_a_layer(self):
        for a, layer_a, box_a in PLAN["drawing"].shapes:
            for b, layer_b, box_b in PLAN["drawing"].shapes:
                if a != b and layer_a == layer_b:
                    self.assertGreaterEqual(gap(box_a, box_b), gt.MIN_SPACE_UM, f"{a}/{b} {layer_a} {box_a} {box_b}")
        self.assertEqual(min(shapes_on("bs", gt.L_MET3))[0], min(shapes_on("clk", gt.L_MET3))[0])

    def test_nothing_is_drawn_inside_the_digital_die_beyond_the_two_landings(self):
        die = PLAN["decimator"]["die"]
        origin = PLAN["decimator"]["origin"]
        for net, layer, box in PLAN["drawing"].shapes:
            if not overlaps(box, die):
                continue
            self.assertIn(net, ("bs", "clk"))
            self.assertEqual(layer, gt.L_MET3)
            self.assertEqual(box[0], origin[0] - gt.STUB_OVERLAP_UM)
            pin = "din" if net == "bs" else "clk"
            self.assertTrue(PLAN["stubs"][pin][1] - gt.W_UM / 2 <= box[1] and box[3] <= PLAN["stubs"][pin][3] + gt.W_UM / 2)

    def test_the_shield_surrounds_the_bitstream_and_clears_the_clock(self):
        column, = shapes_on("bs", gt.L_MET4)
        west, east = PLAN["shield"]["walls"]
        self.assertAlmostEqual(west[1] + gt.WALL_GAP_UM, column[0], places=6)
        self.assertAlmostEqual(east[0] - gt.WALL_GAP_UM, column[2], places=6)
        self.assertAlmostEqual(west[1] - west[0], gt.W_UM, places=6)
        self.assertAlmostEqual(east[1] - east[0], gt.W_UM, places=6)
        self.assertAlmostEqual(west[0] - PLAN["decimator"]["origin"][0], gt.DIE_GAP_UM, places=6)
        y0, y1 = PLAN["shield"]["y"]
        walls = [b for b in shapes_on(gt.SHIELD, gt.L_MET4) if b[1] == y0]
        self.assertEqual(walls, [[west[0], y0, west[1], y1], [east[0], y0, east[1], y1]])
        plane = [b for b in shapes_on(gt.SHIELD, gt.L_MET3) if b[0] == west[0] and b[2] == east[1]]
        upper, lower = sorted(plane, key=lambda p: -p[3])
        self.assertEqual(len(plane), 2)
        self.assertLess(upper[1], INS["modulator"]["bs"]["met3"][1])
        clk_column, = shapes_on("clk", gt.L_MET4)
        clk_strip = [s for s in shapes_on("clk", gt.L_MET3) if s[0] < east[0]][0]
        for box in (*plane, *walls):
            self.assertGreaterEqual(gap(box, clk_column), gt.MIN_SPACE_UM)
        for box in plane:
            self.assertGreaterEqual(gap(box, clk_strip), gt.MIN_SPACE_UM)
            self.assertGreaterEqual(gap(box, INS["modulator"]["bs"]["met3"]), gt.CLEAR_UM - 1e-9)
            self.assertGreaterEqual(gap(box, shapes_on("bs", gt.L_MET3)[1]), gt.CLEAR_UM - 1e-9)
            self.assertGreaterEqual(gap(box, INS["modulator"]["clk"]["met3"]), gt.MIN_SPACE_UM)
        self.assertTrue(upper[1] > clk_strip[3] and lower[3] < clk_strip[1])
        self.assertTrue(east[1] < clk_column[0] and west[1] < column[0] and east[0] > column[2])
        for strip in (shapes_on("bs", gt.L_MET3)[-1], clk_strip):
            self.assertGreaterEqual(gap(lower, strip), gt.CLEAR_UM - 1e-9)

    def test_the_shield_ties_to_the_guard_ring_west_of_the_bitstream_pad(self):
        licon = INS["modulator"]["tie_licon"]
        tie = PLAN["shield"]["tie"]
        self.assertAlmostEqual(tie[0], (licon[0] + licon[2]) / 2, places=6)
        self.assertAlmostEqual(tie[1], (licon[1] + licon[3]) / 2, places=6)
        self.assertLess(licon[2], INS["modulator"]["bs"]["met1"][0] - gt.TIE_CLEAR_UM)
        self.assertLess(licon[1], INS["modulator"]["outline"][1] + 2.0)
        mcon, = shapes_on(gt.SHIELD, gt.L_MCON)
        self.assertAlmostEqual((mcon[0] + mcon[2]) / 2, tie[0], places=6)
        self.assertAlmostEqual((mcon[1] + mcon[3]) / 2, tie[1], places=6)
        self.assertEqual(PLAN["drawing"].labels, [(gt.L_MET1_LABEL, "vssa", *tie)])
        layers = {layer for net, layer, _b in PLAN["drawing"].shapes if net == gt.SHIELD}
        self.assertEqual(layers, {gt.L_MCON, gt.L_MET1, gt.L_VIA, gt.L_MET2, gt.L_VIA2, gt.L_MET3, gt.L_VIA3, gt.L_MET4})
        self.assertEqual(sorted({n for n, _l, _b in PLAN["drawing"].shapes}), ["bs", "clk", "vssa"])
        west = PLAN["shield"]["walls"][0]
        for layer in (gt.L_MET3, gt.L_MET4):
            pad = [b for b in shapes_on(gt.SHIELD, layer) if b[0] < tie[0] < b[2] and b[1] < tie[1] < b[3]]
            self.assertEqual(len(pad), 2)
            spine = max(pad, key=lambda b: b[2])
            self.assertEqual(spine, [round(tie[0] - gt.W_UM / 2, 6), round(tie[1] - gt.W_UM / 2, 6), west[1],
                                     round(tie[1] + gt.W_UM / 2, 6)])

    def test_every_via3_is_inside_its_wall_and_the_plane_and_off_the_clock(self):
        west, east = PLAN["shield"]["walls"]
        tie = PLAN["shield"]["tie"]
        cuts = [c for c in shapes_on(gt.SHIELD, gt.L_VIA3) if abs(c[0] - tie[0]) > gt.W_UM]
        self.assertEqual(len(cuts), len(PLAN["shield"]["via3"]))
        self.assertEqual(len(cuts), 100)
        for cut in cuts:
            wall = west if (cut[0] + cut[2]) / 2 < west[1] else east
            self.assertTrue(wall[0] < cut[0] and cut[2] < wall[1])
            self.assertTrue(any(p[1] < cut[1] and cut[3] < p[3] for p in PLAN["shield"]["plane"]))
            y = (cut[1] + cut[3]) / 2
            self.assertFalse(PLAN["shield"]["slot"][0] - 0.2 <= y <= PLAN["shield"]["slot"][1] + 0.2)

    def test_the_plan_is_deterministic(self):
        again = gt.make_plan(gt.read_inputs())
        self.assertEqual(again["drawing"].shapes, PLAN["drawing"].shapes)
        self.assertEqual(again["shield"], PLAN["shield"])

    def test_the_clearance_check_passes_and_names_the_four_required_contacts(self):
        self.assertEqual(CLEAR["required_contacts"],
                         {"bs on decimator": 1, "bs on modulator": 2, "clk on decimator": 1, "clk on modulator": 2})
        self.assertEqual(CLEAR["same_net_pin_metal"], {"bs on decimator": 1, "clk on decimator": 1})

    def test_the_clearance_check_refuses_a_tie_moved_onto_the_bitstream_pad(self):
        bad = copy.deepcopy(PLAN)
        tie = PLAN["shield"]["tie"]
        dx, dy = INS["modulator"]["bs"]["xy"][0] - tie[0], INS["modulator"]["bs"]["xy"][1] - tie[1]
        bad["drawing"].shapes = [
            (net, layer, [box[0] + dx, box[1] + dy, box[2] + dx, box[3] + dy] if net == gt.SHIELD and box[3] <= tie[1] + gt.W_UM else box)
            for net, layer, box in PLAN["drawing"].shapes]
        with self.assertRaisesRegex(RuntimeError, "clear the placed streams"):
            gt.check_clear(bad, INS)


class Grades(unittest.TestCase):
    def test_the_committed_components_report_passes_both_grades(self):
        grade = gt.grade_components(COMPONENTS)
        self.assertTrue(grade["pass"], grade)
        rails = grade["rail_separation"]["rail_components"]
        self.assertEqual(len({rails[r][0] for r in gt.RAILS}), 4)
        cross = grade["crossing"]["probes"]
        self.assertEqual(set(cross["bs_run"]["labels"]), {"A2", "B", "bs", "din"})
        self.assertIn("vssa", cross["shield_plane"]["labels"])
        self.assertNotIn("VSSD", cross["shield_plane"]["labels"])

    def test_the_excerpt_keeps_exactly_what_the_grade_reads(self):
        raw = {"components": COMPONENTS["components"] + [{"id": "adc_top:9", "labels": ["A"], "bbox_um": {},
                                                            "conductors": [], "vias": []}],
               "probes": COMPONENTS["probes"], "component_count": 17114, "schema_version": 1,
               "top": "adc_top", "dbu_um": 0.001, "region_um": None}
        request = {"conductors": COMPONENTS["conductors"], "vias": COMPONENTS["vias"],
                   "label_layers": COMPONENTS["label_layers"]}
        excerpt = gt.components_excerpt(raw, request, "layout/top/adc_top.gds")
        self.assertEqual([c["id"] for c in excerpt["components"]], [c["id"] for c in COMPONENTS["components"]])
        self.assertEqual(excerpt["component_count"], 17114)
        self.assertTrue(gt.grade_components(excerpt)["pass"])

    def test_the_rail_grade_sees_a_merged_rail(self):
        report = copy.deepcopy(COMPONENTS)
        vdda = component(report, gt.rail_separation(report)["rail_components"]["vdda"][0])
        vdda["labels"].append("VSSD")
        rails = gt.rail_separation(report)
        self.assertFalse(rails["pass"])
        self.assertEqual(rails["merged_components"], [vdda["id"]])

    def test_the_rail_grade_requires_every_rail(self):
        report = copy.deepcopy(COMPONENTS)
        rails = gt.rail_separation(report)["rail_components"]
        report["components"] = [c for c in report["components"] if c["id"] not in rails["VDDD"]]
        rails = gt.rail_separation(report)
        self.assertFalse(rails["pass"])
        self.assertEqual(rails["rail_components"]["VDDD"], [])

    def test_the_crossing_grade_sees_a_broken_crossing(self):
        report = copy.deepcopy(COMPONENTS)
        probe(report, "bs_decimator_pin")["component_id"] = gt.crossing(report)["probes"]["clk_run"]["component_id"]
        cross = gt.crossing(report)
        self.assertFalse(cross["pass"])
        self.assertFalse(cross["checks"]["bs_is_one_conductor"])
        self.assertTrue(cross["checks"]["clk_is_one_conductor"])

    def test_the_crossing_grade_sees_two_nets_shorted(self):
        report = copy.deepcopy(COMPONENTS)
        probe(report, "bs_run")["component_id"] = probe(report, "clk_run")["component_id"]
        self.assertFalse(gt.crossing(report)["checks"]["three_distinct_nets"])

    def test_the_crossing_grade_sees_an_untied_shield(self):
        report = copy.deepcopy(COMPONENTS)
        for name in ("shield_tie", "shield_west_wall", "shield_east_wall", "shield_plane"):
            probe(report, name)["component_id"] = probe(report, "bs_run")["component_id"]
        cross = gt.crossing(report)
        self.assertFalse(cross["pass"])
        self.assertFalse(cross["checks"]["shield_is_the_vssa_component"])

    def test_a_probe_that_finds_nothing_fails(self):
        report = copy.deepcopy(COMPONENTS)
        probe(report, "shield_plane").update(found=False, component_id=None)
        self.assertFalse(gt.crossing(report)["pass"])

    def test_the_committed_drc_report_is_clean_at_the_crossing(self):
        crossing = gt.grade_drc(DRC, PLAN)
        self.assertTrue(crossing["pass"])
        self.assertEqual(crossing["crossing_violation_count"], 0)
        self.assertEqual(crossing["deck_violations"], DRC["violation_count"])
        self.assertEqual(crossing["elsewhere"],
                         {"modulator": DRC["violation_count"]} if DRC["violation_count"] else {})
        self.assertEqual(DRC["file"], {"path": "layout/top/adc_top.gds", "scope": "repo"})
        self.assertEqual(DRC["crossing"], crossing)

    def test_the_drc_grade_sees_a_violation_at_the_crossing(self):
        drc = copy.deepcopy(DRC)
        drc["violations"].append(bbox_violation("met4.space.1", *PLAN["shield"]["tie"]))
        crossing = gt.grade_drc(drc, PLAN)
        self.assertFalse(crossing["pass"])
        self.assertEqual(crossing["crossing_violation_count"], 1)

    def test_the_drc_grade_sees_a_violation_outside_both_blocks(self):
        drc = copy.deepcopy(DRC)
        drc["violations"].append(bbox_violation("met4.width.1", 540.0, -100.0))
        crossing = gt.grade_drc(drc, PLAN)
        self.assertFalse(crossing["pass"])
        self.assertEqual(crossing["elsewhere"].get("outside both blocks"), 1)


class Committed(unittest.TestCase):
    def test_the_stream_holds_the_plan(self):
        placed = gt.check_placed(TOP, PLAN)
        self.assertEqual(placed["instances"], ["decimator__decimator", "modulator__modulator", placed["route_cell"]])
        self.assertEqual(SUMMARY["placement"]["route_cell"], placed["route_cell"])

    def test_the_summary_is_the_plan(self):
        self.assertEqual(gt.plan_view(SUMMARY), gt.plan_view(gt.build_summary(PLAN, INS, {}, SUMMARY["placement"], CLEAR)))

    def test_the_summary_pins_the_inputs_and_the_stream(self):
        self.assertEqual(SUMMARY["inputs"]["decimator"]["sha256"], CRITERION_DECIMATOR_SHA)
        self.assertEqual(SUMMARY["evidence"]["stream_sha256"], sha256_of(TOP / "adc_top.gds"))
        self.assertEqual(COMPONENTS["input_sha256"], SUMMARY["evidence"]["stream_sha256"])
        self.assertEqual(DRC["provenance"]["input"]["content_hash"], "sha256:" + SUMMARY["evidence"]["stream_sha256"])
        self.assertEqual(DRC["provenance"]["klt_version"], (REPO / ".github" / "klt-version").read_text().strip())
        self.assertEqual(SUMMARY["evidence"]["components"], gt.grade_components(COMPONENTS))

    def test_the_lengths_are_what_the_plan_draws(self):
        bs, clk = SUMMARY["crossings"]["bs"], SUMMARY["crossings"]["clk"]
        self.assertAlmostEqual(bs["run_um"], PLAN["pads"]["bs"]["xy"][1] - PLAN["pins"]["din"][1], places=3)
        self.assertAlmostEqual(clk["run_um"], PLAN["pads"]["clk"]["xy"][1] - PLAN["pins"]["clk"][1], places=3)
        self.assertAlmostEqual(bs["length_um"], bs["run_um"] + bs["landing_um"], places=3)
        self.assertEqual(SUMMARY["separation"]["distance_um"], 20.0)
        self.assertEqual(SUMMARY["shield"]["net"], "vssa")
        self.assertEqual(SUMMARY["outline_um"], [2.705, -366.965, 532.065, 760.145])

    def test_the_readme_names_the_layers_the_lengths_and_the_outline(self):
        readme = (HERE / "README.md").read_text()
        start = readme.index("## Assembled top")
        ends = [m.start() for m in re.finditer(r"^## ", readme[start + 1:], re.M)]
        section = readme[start:start + 1 + ends[0]] if ends else readme[start:]
        shield = SUMMARY["shield"]
        for needle in (f"{SUMMARY['crossings']['bs']['length_um']} um", f"{SUMMARY['crossings']['clk']['length_um']} um",
                       f"{SUMMARY['size_um'][0]} x {SUMMARY['size_um'][1]} um", "met4 (71/20)", "met3 (70/20)",
                       f"{SUMMARY['separation']['distance_um']:g} um", shield["net"],
                       f"({shield['tied_at_um'][0]}, {shield['tied_at_um'][1]})"):
            self.assertIn(needle, section, needle)
        self.assertRegex(section, r"klt components")

    def test_the_decision_record_names_the_shield_net_and_the_clock_buffer(self):
        record = (REPO / DECISION).read_text()
        self.assertEqual(SUMMARY["shield"]["net"], "vssa")
        self.assertIn("vssa", record)
        self.assertIn("clkbuf_0_clk", record)
        self.assertIn("sky130_fd_sc_hd__buf_4", record)
        self.assertIn("DR-015", (REPO / "spec" / "README.md").read_text())

    def test_the_root_clock_buffer_is_what_the_netlist_says(self):
        text = (REPO / "layout/digital/decimator_pnr.v").read_text()
        loads = re.findall(r"sky130_fd_sc_hd__(\w+)\s+(\S+)\s*\((.*?)\)\s*;", text, re.S)
        on_clk = sorted((cell, name) for cell, name, body in loads if re.search(r"\.A\(\s*clk\s*\)", body))
        self.assertEqual(on_clk, [("buf_4", "clkbuf_0_clk")])
        root = next(body for _cell, name, body in loads if name == "clkbuf_0_clk")
        self.assertRegex(root, r"\.A\(\s*clk\s*\)")
        self.assertRegex(root, r"\.X\(\s*clknet_0_clk\s*\)")

    @unittest.skipUnless(CONTROL_PATH.exists(), "no negative-control report committed")
    def test_the_negative_control_saw_its_bridge(self):
        control = json.loads(CONTROL_PATH.read_text())
        self.assertEqual(control["input_sha256"], SUMMARY["evidence"]["stream_sha256"])
        self.assertTrue(control["grade"]["control_detected_the_bridge"])
        self.assertFalse(control["grade"]["rail_separation"]["pass"])
        self.assertEqual(SUMMARY["evidence"]["negative_control"], control["grade"])
        bridged = control["grade"]["rail_separation"]["rail_components"]
        self.assertEqual(bridged["vssa"], bridged["VSSD"])

    def test_every_probe_the_grade_reads_is_requested_once(self):
        names = [p["name"] for p in gt.components_request(PLAN, INS)["probes"]]
        self.assertEqual(len(names), len(set(names)))
        report = copy.deepcopy(COMPONENTS)
        report["probes"] = []
        self.assertFalse(gt.grade_components(report)["pass"])
        self.assertEqual(sorted(names), sorted(p["name"] for p in COMPONENTS["probes"]))

    def test_the_placed_metal_is_checked_in_a_window_around_the_crossing(self):
        foreign = gt.foreign_shapes(PLAN, INS)
        self.assertGreater(len(foreign), 20)
        boxes = [b for _n, _l, b in PLAN["drawing"].shapes]
        window = [min(b[0] for b in boxes) - gt.CHECK_WINDOW_UM, min(b[1] for b in boxes) - gt.CHECK_WINDOW_UM,
                  max(b[2] for b in boxes) + gt.CHECK_WINDOW_UM, max(b[3] for b in boxes) + gt.CHECK_WINDOW_UM]
        for _source, _layer, box in foreign:
            self.assertTrue(box[2] > window[0] and box[0] < window[2] and box[3] > window[1] and box[1] < window[3])


if __name__ == "__main__":
    unittest.main()
