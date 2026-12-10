"""Tests for the modulator top-level generator's own logic (issue #29). Run:

    python3 -I -m unittest discover -s layout/analog -p 'test_*.py'

``gen_modulator.py`` is the single source of ``layout/analog/modulator.gds``:
it flattens the three reference netlists, lays the top-level latch out as a
CMOS row on the clkgen floorplan, lands every macro pin where klt's access
search certifies it, wires the block on met3/met4 above the cells, and
grades the result (DRC, extract, ring-check).  The klt-backed assertions
are the generator's own, run when it regenerates the stream and again under
``--check``.  What this module pins, with no PDK and no ``klt``, is what a
silent drift would corrupt:

- the schematic as the generator reads it (the flattened device, net and
  port counts, the instance wiring, the one pair of devices a combine pass
  folds) and the sha256 pins on every netlist and cell stream it reads;
- the latch recognised structurally from the top-level device lines;
- the label bookkeeping the extraction is graded against (``expected_labels``
  and ``label_report``, on a faithful extraction and on a short and an open),
  and the landing probes (``landing_report``: which net the extractor finds
  under each landing point, on a faithful answer and on a wrong one);
- ``gds_shapes``, the stream reader the obstacles and labels come through;
- ``TopRouter``, the met3/met4 router's obstacle, search and cut rules;
- the committed evidence and stream against DR-004: which cell is farthest
  from the decimator edge, where the bitstream and clock leave, that nothing
  is on the digital rails, that the ring is closed and tied, that every
  cell sits in the stream where the summary says, and that the item-2
  envelope, the manifest citation and the verdict of record all pin that
  same stream.

The committed streams and evidence are read, never written.
"""
import hashlib
import json
import pathlib
import struct
import sys
import tempfile
import unittest
from collections import Counter
from types import SimpleNamespace
from unittest import mock

from layout_common import L_MET1, L_MET3, L_MET4, L_MCON, L_VIA3, Rect, RouteError

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(HERE))

import gds_shapes as gs  # noqa: E402
from layout_test_common import load_generator  # noqa: E402

gm = load_generator("gen_modulator.py")
SUMMARY = json.loads((HERE / "route-summary.json").read_text())
EXTRACT = json.loads((HERE / "extract-device-count.json").read_text())
RING = json.loads((HERE / "ring-check.report.json").read_text())
DRC = json.loads((HERE / "drc.report.json").read_text())
PORTS = ["vdda", "vssa", "vinp", "vinn", "vrefp", "vrefn", "vcm", "ibias", "clk", "bs"]
DIGITAL_RAILS = {"vddd", "vssd"}


def design():
    return gm.read_design()


def sha256_of(path):
    return hashlib.sha256(pathlib.Path(path).read_bytes()).hexdigest()


def stream(cid):
    """A placed cell as ``expected_labels`` sees it: its id and its met1.pin
    labels.  Read from the committed stream; for the latch cell, which the
    generator composes on the fly and does not commit, from the label
    positions the committed route summary records for its seven pads."""
    if cid == gm.LATCH_CELL:
        labels = [(gm.L_MET1_PIN[0], gm.L_MET1_PIN[1], port, *info["label_um"])
                  for port, info in SUMMARY["cells"][cid]["ports"].items()]
        return SimpleNamespace(id=cid, labels=labels)
    _path, cell_name, _sha = gm.CELL_STREAMS[cid]
    layout = gs.read_layout(HERE / _path)
    return SimpleNamespace(id=cid,
                           labels=[t for t in gs.labels(layout, cell_name)
                                   if (t[0], t[1]) == gm.L_MET1_PIN])


def faithful_extraction(want, unlabelled):
    """An extractor's ``nets[]`` that puts every label exactly where the
    schematic says, plus ``unlabelled`` anonymous nets."""
    nets = [{"name": net, "label_positions_um": [{"text": t, "x_um": 0.0, "y_um": 0.0}
                                                 for t in texts]}
            for net, texts in want.items()]
    nets += [{"name": f"${i}", "label_positions_um": []} for i in range(unlabelled)]
    return {"nets": nets, "merged_net_labels": [], "split_net_labels": []}


def top_layout():
    return gs.read_layout(HERE / "modulator.gds")


def gds_real8(value):
    """Encode as GDSII REAL_8 (excess-64 base-16) independently of the reader."""
    sign = 0x80 if value < 0 else 0
    m = abs(value)
    exponent = 64
    while m >= 1.0:
        m /= 16.0
        exponent += 1
    while m < 1.0 / 16.0:
        m *= 16.0
        exponent -= 1
    return bytes([sign | exponent]) + round(m * (1 << 56)).to_bytes(7, "big")


class TheSchematic(unittest.TestCase):
    def setUp(self):
        self.d = design()

    def test_ports_are_the_subckt_line_in_order(self):
        self.assertEqual(self.d["ports"], PORTS)
        self.assertEqual(len(self.d["ports"]), 10)

    def test_flattened_counts_lines_combined_and_folded(self):
        self.assertEqual(len(self.d["devices"]), 236)
        self.assertEqual(len(self.d["top_devices"]), 20)
        self.assertEqual(self.d["lines"], {"cap_mim_m3_1": 18, "nfet_01v8": 84,
                                           "nfet_01v8_lvt": 28, "pfet_01v8": 69,
                                           "pfet_01v8_lvt": 28, "res_high_po": 5,
                                           "res_xhigh_po": 4})
        # the same combine pass on both sides folds exactly one pair
        self.assertEqual(self.d["combined"]["nfet_01v8"], 83)
        for model, n in self.d["lines"].items():
            if model != "nfet_01v8":
                self.assertEqual(self.d["combined"][model], n, model)
        self.assertEqual(self.d["folded"], [{"model": "nfet_01v8",
                                             "terminals": ["ibias", "ibias", "vssa", "vssa"],
                                             "devices": 2,
                                             "instances": ["xi1.xota.XMB1", "xi2.xota.XMB1"]}])
        self.assertEqual(sum(self.d["drawn"].values()),
                         sum(d.m for d in self.d["devices"]))
        self.assertEqual(len(self.d["nets"]), 105)

    def test_the_instances_are_the_four_cells_and_their_wiring(self):
        wiring = self.d["wiring"]
        self.assertEqual(sorted(wiring), ["latch", "xclk", "xcmp", "xi1", "xi2"])
        self.assertEqual(wiring["xi1"]["vinp"], "vinp")
        self.assertEqual(wiring["xi1"]["voutp"], "o1p")
        # the second integrator reads the first one's output
        self.assertEqual(wiring["xi2"]["vinp"], "o1p")
        self.assertEqual(wiring["xi2"]["vinn"], "o1n")
        self.assertEqual(wiring["xi2"]["voutp"], "o2p")
        # the comparator is on the analog rails and clocked by phi1 (DR-004 item 1)
        self.assertEqual(wiring["xcmp"]["vdda"], "vdda")
        self.assertEqual(wiring["xcmp"]["vssa"], "vssa")
        self.assertEqual(wiring["xcmp"]["clk"], "phi1")
        self.assertEqual(wiring["xcmp"]["vinp"], "o2p")
        self.assertEqual(wiring["xclk"]["clk"], "clk")
        self.assertEqual(sorted(wiring["latch"]), sorted(gm.LATCH_PORTS))
        for cid, nets in wiring.items():
            self.assertFalse(DIGITAL_RAILS & set(nets.values()), cid)

    def test_reference_netlists_are_pinned_to_the_committed_bytes(self):
        for rel_path, want in gm.NETLISTS.items():
            self.assertEqual(sha256_of(REPO / rel_path), want, rel_path)

    def test_cell_streams_are_pinned_to_the_committed_bytes(self):
        for cid, (rel_path, _cell, want) in gm.CELL_STREAMS.items():
            self.assertEqual(sha256_of(HERE / rel_path), want, cid)
        # the comparator import is the sibling's stream at the reuse pin
        provenance = (HERE / "comparator" / "PROVENANCE.md").read_text()
        self.assertIn(gm.CELL_STREAMS["xcmp"][2], provenance)
        lock = json.loads((REPO / "reuse.lock.json").read_text())
        commit = next(i["commit"] for i in lock["imports"] if i["block"] == "comparator")
        self.assertIn(commit, provenance)

    def test_parse_device_line_multiplicity(self):
        line = "XM a g s b sky130_fd_pr__nfet_01v8 L=0.15 W=1 nf=1 m=2 mult=2"
        self.assertEqual(gm.parse_device_line(line)[3], 2)
        self.assertEqual(gm.parse_device_line(line.replace("m=2 mult=2", "M=2"))[3], 2)
        self.assertEqual(gm.parse_device_line(line.replace(" m=2 mult=2", ""))[3], 1)
        with self.assertRaisesRegex(gm.NetlistError, "m and mult disagree"):
            gm.parse_device_line(line.replace("mult=2", "mult=3"))

    def test_model_family_keeps_the_flavour_and_drops_the_prefix_and_bin(self):
        family = gm.model_family
        self.assertEqual(family("sky130_fd_pr__nfet_01v8_lvt"), "nfet_01v8_lvt")
        self.assertEqual(family("sky130_fd_pr__res_xhigh_po_0p35"), "res_xhigh_po")
        self.assertEqual(family("sky130_fd_pr__cap_mim_m3_1"), "cap_mim_m3_1")
        self.assertEqual(family("nfet"), "nfet")

    def test_flattening_maps_ports_case_insensitively_and_qualifies_internal_nets(self):
        text = (
            ".subckt top vdda vssa in out\n"
            "xr vdda VSSA in out block\n"
            "XM0 out in vdda vdda sky130_fd_pr__pfet_01v8 L=0.15 W=1\n"
            ".ends\n"
            ".subckt block vdda vssa inp outp\n"
            "XM1 OUTP INP n vssa sky130_fd_pr__nfet_01v8 L=0.15 W=1\n"
            "+ ad=0.1 as=0.1\n"
            "XM2 n inp OUTP vdda sky130_fd_pr__pfet_01v8 L=0.15 W=1\n"
            ".ends\n"
        )
        subckts = gm.parse_subckts(text)
        devices, instances = gm.flatten_design(subckts, "top")
        self.assertEqual([d.path + d.name for d in devices], ["xr.XM1", "xr.XM2", "XM0"])
        # VSSA on the instance is the port `vssa` whatever its case; OUTP and
        # INP inside block are its ports `outp`/`inp`, mapped through the
        # instance to top's nets; `n` is block's own net, qualified
        self.assertEqual(devices[0].terminals, ("out", "in", "xr.n", "vssa"))
        self.assertEqual(devices[1].terminals, ("xr.n", "in", "out", "vdda"))
        self.assertEqual(devices[0].params["ad"], "0.1")
        self.assertEqual(instances[0]["nets"], {"vdda": "vdda", "vssa": "vssa", "inp": "in",
                                                "outp": "out"})

    def test_flattening_refuses_what_it_cannot_lay_out(self):
        with self.assertRaisesRegex(gm.NetlistError, "3 nets for block's 5 ports"):
            gm.flatten_design(gm.parse_subckts(
                ".subckt top a b c\nxr a b c block\n.ends\n"
                ".subckt block p q r s t\n.ends\n"), "top")
        with self.assertRaisesRegex(gm.NetlistError, "only X statements"):
            gm.flatten_design(gm.parse_subckts(
                ".subckt top a\nR0 a 0 1k\n.ends\n"), "top")


class TheLatchRow(unittest.TestCase):
    def setUp(self):
        self.devices, self.gates = gm.latch_gates(design()["top_devices"])

    def test_the_latch_is_two_nand2_and_six_inverters_in_gate_order(self):
        kinds = Counter(g.kind for g in self.gates.values())
        self.assertEqual(kinds, {"nand2": 2, "inv": 6})
        self.assertEqual(sorted(self.gates), sorted(gm.LATCH_GATE_ORDER))
        self.assertEqual(len(gm.LATCH_GATE_ORDER), len(self.gates))
        # the cross-coupled pair: each NAND reads the other's output
        self.assertEqual(sorted(self.gates["q"].inputs), ["outn", "qb"])
        self.assertEqual(sorted(self.gates["qb"].inputs), ["outp", "q"])
        # and the three buffers: dp = !!q, dn = !!qb, bs = !!q
        for out, src in (("dpn", "q"), ("dp", "dpn"), ("dnn", "qb"), ("dn", "dnn"),
                         ("bsn", "q"), ("bs", "bsn")):
            self.assertEqual(self.gates[out].inputs, [src], out)
        self.assertEqual(len(self.devices), 20)
        self.assertEqual(Counter(d.model for d in self.devices), {"nfet": 10, "pfet": 10})

    def test_a_gate_or_net_order_that_drifted_from_the_netlist_is_refused(self):
        with mock.patch.object(gm, "LATCH_GATE_ORDER", gm.LATCH_GATE_ORDER[:-1]):
            with self.assertRaisesRegex(gm.NetlistError, "LATCH_GATE_ORDER"):
                gm.latch_gates(design()["top_devices"])
        with mock.patch.object(gm, "LATCH_NET_ORDER", gm.LATCH_NET_ORDER + ("elsewhere",)):
            with self.assertRaisesRegex(gm.NetlistError, "LATCH_NET_ORDER"):
                gm.latch_gates(design()["top_devices"])

    def test_a_top_level_device_that_is_not_a_plain_mosfet_is_refused(self):
        top = [d for d in design()["top_devices"]]
        top.append(SimpleNamespace(name="XC", model="cap_mim_m3_1", terminals=("a", "b"),
                                   m=1, params={}, path=""))
        with self.assertRaisesRegex(gm.NetlistError, "not a plain 1.8 V MOSFET"):
            gm.latch_gates(top)


class LabelsAndTheExtractionGrade(unittest.TestCase):
    def setUp(self):
        self.d = design()
        self.cells = {cid: stream(cid) for cid in (*gm.CELL_STREAMS, gm.LATCH_CELL)}
        self.want = gm.expected_labels(self.d, self.cells)

    def test_expected_labels_on_the_committed_cells(self):
        # the integrator carries its OTA's port labels too: the OTA output
        # is the integrating node, and the second integrator's input is the
        # first one's output
        self.assertEqual(self.want["o1p"], ["outp", "vinp", "voutp"])
        self.assertEqual(self.want["o2n"], ["VINN", "outn", "voutn"])
        # the comparator's upper-case labels are its ports
        self.assertEqual(self.want["phi1"], ["CLK", "phi1"])
        self.assertEqual(self.want["vdda"], ["VDD", "vdda"])
        self.assertEqual(self.want["vssa"], ["GND", "vssa"])
        self.assertEqual(self.want["outp"], ["OUTP", "outp"])
        # the OTA inputs inside each integrator are two different nets
        self.assertEqual(self.want["xi1.sump"], ["inn"])
        self.assertEqual(self.want["xi2.sump"], ["inn"])
        self.assertNotIn("xi1:inn", self.want)
        for port in PORTS:
            self.assertIn(port, self.want[port])
        # 26 labelled nets over the 69 labels the cells carry and the top's 10
        self.assertEqual(len(self.want), 26)
        self.assertEqual(sum(len(c.labels) for c in self.cells.values()), 69)
        for cid, cell in self.cells.items():
            for _layer, _datatype, text, _x, _y in cell.labels:
                self.assertIn(text, {t for texts in self.want.values() for t in texts}, (cid, text))

    def test_the_committed_evidence_is_what_the_code_derives_today(self):
        groups = EXTRACT["label_groups"]
        self.assertEqual(groups["expected_merged"],
                         [{"net": net, "labels": sorted(set(texts))}
                          for net, texts in self.want.items() if len(set(texts)) > 1])
        found = sorted(tuple(sorted(set(e["labels"]))) for e in groups["found_merged"])
        self.assertEqual(found, sorted(tuple(sorted(set(texts))) for texts in self.want.values()
                                       if len(set(texts)) > 1))
        self.assertEqual(groups["labelled_nets"], {"schematic": 26, "extracted": 26})
        self.assertEqual(groups["unlabelled_nets"], {"schematic": 79, "extracted": 79})
        self.assertTrue(groups["pass"])
        self.assertEqual(groups["missing_groups"], [])
        self.assertEqual([g for g in groups["unexpected_groups"] if g], [])

    def test_a_faithful_extraction_passes(self):
        unlabelled = len(self.d["nets"]) - len(self.want)
        report = gm.label_report(faithful_extraction(self.want, unlabelled), self.d, self.cells)
        self.assertTrue(report["pass"])
        self.assertEqual(report["expected_split"], {"inn": 2, "inp": 2, "outn": 3, "outp": 3,
                                                    "vinn": 2, "vinp": 2, "voutn": 2, "voutp": 2})
        self.assertEqual(report["found_split"], report["expected_split"])

    def test_a_short_between_two_nets_fails(self):
        """vdda and ibias merged: one net carries both label sets, and the
        two singles the schematic expects are missing."""
        want = {k: list(v) for k, v in self.want.items()}
        want["vdda"] = sorted(want["vdda"] + want.pop("ibias"))
        report = gm.label_report(faithful_extraction(want, len(self.d["nets"]) - len(want)),
                                 self.d, self.cells)
        self.assertFalse(report["pass"])
        self.assertEqual(report["unexpected_groups"], [["VDD", "ibias", "vdda"]])
        self.assertEqual(sorted(report["missing_groups"]), [["VDD", "vdda"], ["ibias"]])

    def test_an_open_fails(self):
        """The first integrator's output no longer reaches the second one's
        input: one expected group of three is missing, two nets carry parts."""
        want = {k: list(v) for k, v in self.want.items()}
        a, b, c = want.pop("o1p")
        want["o1p:a"] = [a, c]
        want["o1p:b"] = [b]
        report = gm.label_report(faithful_extraction(want, len(self.d["nets"]) - len(want) + 1),
                                 self.d, self.cells)
        self.assertFalse(report["pass"])
        self.assertEqual(report["missing_groups"], [sorted([a, b, c])])
        self.assertEqual(sorted(report["unexpected_groups"]), [sorted([a, c]), [b]])

    def test_an_unlabelled_net_count_that_drifted_fails(self):
        report = gm.label_report(faithful_extraction(self.want, 80), self.d, self.cells)
        self.assertFalse(report["pass"])
        self.assertEqual(report["unlabelled_nets"], {"schematic": 79, "extracted": 80})

    def test_the_committed_extraction_evidence_passes_and_names_the_folded_pair(self):
        self.assertTrue(EXTRACT["pass"])
        self.assertTrue(EXTRACT["check"]["pass"])
        self.assertEqual(EXTRACT["check"]["expected"], EXTRACT["netlist_combined_counts"])
        self.assertEqual(EXTRACT["check"]["found"], EXTRACT["check"]["expected"])
        self.assertEqual(EXTRACT["netlist_counts"], self.d["lines"])
        self.assertEqual(EXTRACT["netlist_combined_counts"], self.d["combined"])
        self.assertEqual(EXTRACT["netlist_folded_devices"], self.d["folded"])
        self.assertEqual(EXTRACT["extracted_pins"], sorted(PORTS))
        self.assertEqual(EXTRACT["net_count"], {"schematic": 105, "extracted": 105, "pass": True})
        self.assertEqual(EXTRACT["unmodelled_layers"], [])
        for layer in EXTRACT["ignored_layers"]:
            self.assertIn((layer["layer"], layer["datatype"]), gm.KNOWN_IGNORED_LAYERS)
        self.assertEqual(EXTRACT["ring_check"], {"pass": True, "tie": "tied"})
        self.assertEqual(EXTRACT["latch"]["pins"],
                         sorted(gm.LATCH_PORTS))
        self.assertEqual(EXTRACT["latch"]["drc"], {"status": "clean", "violation_count": 0})

    def test_top_route_cell_is_read_back_from_the_stream(self):
        self.assertEqual(gm.top_route_cell(HERE), "route__ROUTE$6")

    def test_every_committed_landing_probe_sits_on_the_schematic_net(self):
        """``klt extract --probe`` at every landing point: the net under it
        carries exactly the labels the schematic puts on that port's net."""
        block = EXTRACT["landing_probes"]
        self.assertTrue(block["pass"])
        pairs = [(cid, port) for cid, cell in SUMMARY["cells"].items() for port in cell["ports"]]
        self.assertEqual(block["count"], len(pairs))
        self.assertEqual([(r["cell"], r["port"]) for r in block["probes"]], pairs)
        for row in block["probes"]:
            port = SUMMARY["cells"][row["cell"]]["ports"][row["port"]]
            self.assertEqual(row["at_um"], port["landing_um"], (row["cell"], row["port"]))
            self.assertEqual(row["net"], port["net"])
            self.assertEqual(row["expected_labels"], sorted(set(self.want[row["net"]])))
            self.assertEqual(row["found_labels"], row["expected_labels"])
            # the extractor names a port's net by its declared pin, and every
            # other net by the labels it carries (``a|b``); the schematic's
            # own name for an internal net is in neither
            if row["net"] in PORTS:
                self.assertEqual(row["extracted_net"], row["net"])
            else:
                self.assertEqual(set(row["extracted_net"].split("|")), set(row["found_labels"]))
            run = set(port["pad_sides_um"]) == {"70/20", "71/20"}
            self.assertEqual(row["layer"], "metal3" if run else "metal1", (row["cell"], row["port"]))
        # the comparator's supply landings are the renamed pins: VDD/GND
        # labels on the vdda/vssa nets; the run landings are probed on met3
        by = {(r["cell"], r["port"]): r for r in block["probes"]}
        self.assertEqual(by[("xcmp", "vdda")]["found_labels"], ["VDD", "vdda"])
        self.assertEqual(by[("xcmp", "vssa")]["found_labels"], ["GND", "vssa"])
        self.assertEqual(by[("xi1", "voutp")]["layer"], "metal3")
        self.assertEqual(by[("xi1", "voutn")]["layer"], "metal3")

    def test_the_landing_grade_fails_a_probe_on_the_wrong_net(self):
        """A faithful answer passes; a landing on a neighbour's conductor, on
        a net carrying only part of the labels, on an anonymous conductor, on
        nothing, or one the extractor never answered each fails and say what
        was found instead."""
        report = faithful_extraction(self.want, len(self.d["nets"]) - len(self.want))
        probes = [("xi1_vdda", "metal1", 1.0, 2.0, "xi1", "vdda", "vdda"),
                  ("xi1_ibias", "metal1", 3.0, 4.0, "xi1", "ibias", "ibias"),
                  ("xcmp_vdda", "metal1", 5.0, 6.0, "xcmp", "vdda", "vdda"),
                  ("xclk_phi1", "metal1", 7.0, 8.0, "xclk", "phi1", "phi1"),
                  ("latch_bs", "metal1", 9.0, 10.0, "latch", "bs", "bs")]
        report["nets"].append({"name": "vdda:half", "label_positions_um": [{"text": "vdda"}]})
        report["probes"] = [
            {"name": "xi1_vdda", "found": True, "net": "vdda"},
            # the bias landing sits on the supply: vdda's labels come back
            {"name": "xi1_ibias", "found": True, "net": "vdda"},
            # the comparator's supply landing found only the top's own label
            {"name": "xcmp_vdda", "found": True, "net": "vdda:half"},
            # on an anonymous conductor
            {"name": "xclk_phi1", "found": True, "net": "$0"},
            # answered, but on nothing
            {"name": "latch_bs", "found": False, "net": None},
        ]
        graded = gm.landing_report(report, probes, self.want)
        self.assertFalse(graded["pass"])
        self.assertEqual(graded["count"], 5)
        good, bias, half, anon, nothing = graded["probes"]
        self.assertTrue(good["pass"])
        self.assertEqual(good["found_labels"], ["VDD", "vdda"])
        self.assertFalse(bias["pass"])
        self.assertEqual(bias["expected_labels"], ["ibias"])
        self.assertEqual(bias["found_labels"], ["VDD", "vdda"])
        self.assertFalse(half["pass"])
        self.assertEqual(half["found_labels"], ["vdda"])
        self.assertFalse(anon["pass"])
        self.assertEqual(anon["found_labels"], [])
        self.assertFalse(nothing["pass"])
        self.assertIsNone(nothing["found_labels"])
        # a probe the report never answers fails the same way
        del report["probes"][-1]
        again = gm.landing_report(report, probes, self.want)["probes"][-1]
        self.assertFalse(again["pass"])
        self.assertIsNone(again["extracted_net"])
        # and with every answer faithful the whole block passes
        report["probes"] = [{"name": n, "found": True, "net": net}
                            for n, _l, _x, _y, _c, _p, net in probes]
        self.assertTrue(gm.landing_report(report, probes, self.want)["pass"])


class GdsShapes(unittest.TestCase):
    def test_transform_follows_the_gdsii_order_reflect_then_rotate(self):
        # the GDSII STRANS reflection is about the x axis: (x, y) -> (x, -y)
        reflected = gs.Transform.gds(110.77, 68.54, reflect=True)
        self.assertEqual((reflected.a, reflected.b, reflected.c, reflected.d), (1.0, 0.0, 0.0, -1.0))
        self.assertAlmostEqual(reflected.point(10.0, 5.0)[0], 120.77, places=9)
        self.assertAlmostEqual(reflected.point(10.0, 5.0)[1], 63.54, places=9)
        # klayout's m90 (that reflection, then 90 degrees) swaps x and y
        m90 = gs.Transform.gds(0.0, 0.0, reflect=True, angle=90.0)
        self.assertEqual(m90.point(3.0, 8.0), (8.0, 3.0))
        r90 = gs.Transform.gds(0.0, 0.0, angle=90.0)
        self.assertEqual(r90.point(3.0, 8.0), (-8.0, 3.0))
        # an instance inside an instance: the inner placement first, then
        # the outer one on its image (rotate about the origin, then displace)
        inner = gs.Transform.gds(1.0, 2.0)
        outer = gs.Transform.gds(10.0, 20.0, angle=180.0)
        self.assertEqual(inner.then(outer).point(1.0, 1.0), (8.0, 17.0))
        self.assertEqual(outer.then(inner).point(1.0, 1.0), (10.0, 21.0))

    def test_real8_and_records(self):
        # hand-encoded excess-64 base-16: 1.0 = 1/16 x 16^1, 0.5 = 1/2 x 16^0,
        # -2.0 = -(1/8 x 16^1)
        self.assertEqual(gs.real8(bytes([0x41, 0x10, 0, 0, 0, 0, 0, 0])), 1.0)
        self.assertEqual(gs.real8(bytes([0x40, 0x80, 0, 0, 0, 0, 0, 0])), 0.5)
        self.assertEqual(gs.real8(bytes([0xC1, 0x20, 0, 0, 0, 0, 0, 0])), -2.0)
        for value in (1.0, 0.5, -2.0, 0.001, 1e-9, 3.75, 1e6):
            self.assertAlmostEqual(gs.real8(gds_real8(value)), value, delta=abs(value) * 1e-15)
        # and the committed stream's own UNITS record: 1 nm and 1 um
        units = next(payload for rtype, payload in gs.records((HERE / "modulator.gds").read_bytes())
                     if rtype == gs.UNITS)
        self.assertAlmostEqual(gs.real8(units[:8]), 0.001, places=12)
        self.assertAlmostEqual(gs.real8(units[8:]), 1e-9, places=18)
        with self.assertRaises(gs.GdsError):
            gs.real8(b"\x00" * 7)
        rec = struct.pack(">HBB", 4 + 2, gs.LAYER, 0x02) + struct.pack(">h", 68)
        self.assertEqual(list(gs.records(rec + rec)), [(gs.LAYER, b"\x00D")] * 2)
        with self.assertRaises(gs.GdsError):
            list(gs.records(struct.pack(">HBB", 2, gs.LAYER, 0x02)))

    def test_a_stream_with_a_path_a_text_and_a_reflected_instance_reads_back(self):
        def rec(rtype, payload, dtype=0x00):
            return struct.pack(">HBB", 4 + len(payload), rtype, dtype) + payload
        pts = lambda *xy: b"".join(struct.pack(">i", v) for v in xy)
        child = (rec(gs.BGNSTR, pts(0, 0)) + rec(gs.STRNAME, b"CHILD\x00")
                 + rec(gs.BOUNDARY, b"") + rec(gs.LAYER, struct.pack(">h", 70))
                 + rec(gs.DATATYPE, struct.pack(">h", 20)) + rec(gs.XY, pts(0, 0, 1000, 2000))
                 + rec(gs.ENDEL, b"") + rec(gs.ENDSTR, b""))
        top = (rec(gs.BGNSTR, pts(0, 0)) + rec(gs.STRNAME, b"TOP\x00")
               + rec(gs.PATH, b"") + rec(gs.LAYER, struct.pack(">h", 71))
               + rec(gs.DATATYPE, struct.pack(">h", 20)) + rec(gs.WIDTH, struct.pack(">i", 200))
               + rec(gs.XY, pts(5000, 0, 5000, 4000)) + rec(gs.ENDEL, b"")
               + rec(gs.TEXT, b"") + rec(gs.LAYER, struct.pack(">h", 68))
               + rec(gs.TEXTTYPE, struct.pack(">h", 5)) + rec(gs.STRING, b"vdda\x00")
               + rec(gs.XY, pts(7000, 3000)) + rec(gs.ENDEL, b"")
               + rec(gs.SREF, b"") + rec(gs.SNAME, b"CHILD\x00")
               + rec(gs.STRANS, struct.pack(">H", gs.REFLECTION)) + rec(gs.MAG, gds_real8(1.0))
               + rec(gs.ANGLE, gds_real8(90.0)) + rec(gs.XY, pts(10000, 20000))
               + rec(gs.ENDEL, b"") + rec(gs.ENDSTR, b""))
        data = (rec(gs.HEADER, struct.pack(">h", 600)) + rec(gs.BGNLIB, pts(0, 0, 0, 0))
                + rec(gs.LIBNAME, b"LIB\x00") + rec(gs.UNITS, gds_real8(1e-3) + gds_real8(1e-9))
                + child + top + rec(gs.ENDLIB, b""))
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "synthetic.gds"
            path.write_bytes(data)
            layout = gs.read_layout(path)
        self.assertEqual(layout.dbu_um, 0.001)
        # the instance is reflect-then-90-degrees (klayout's m90), displaced
        # last: (x, y) -> (y, x) + (10, 20); the 1 x 2 um child lands 2 x 1
        self.assertEqual(list(gs.flatten(layout, "TOP")),
                         [(71, 20, 4.9, -0.1, 5.1, 4.1), (70, 20, 10.0, 20.0, 12.0, 21.0)])
        self.assertEqual(gs.labels(layout, "TOP"), [(68, 5, "vdda", 7.0, 3.0)])
        with self.assertRaises(gs.GdsError):
            list(gs.flatten(layout, "NOWHERE"))

    def test_a_non_stream_is_refused(self):
        with self.assertRaises(gs.GdsError):
            gs.read_layout(HERE / "route-summary.json")


class TopRouter(unittest.TestCase):
    def router(self):
        r = gm.TopRouter(0.0, 400.0, 0.0, 400.0)
        # a 0.5 um wide obstacle on each top layer: a wire one pitch beside
        # it clears it by 0.405 um (the deck wants 0.30), half a pitch is a clash
        r.add_obstacles(L_MET4, [Rect.um(99.75, 50.0, 100.25, 250.0)])
        r.add_obstacles(L_MET3, [Rect.um(20.0, 199.75, 300.0, 200.25)])
        return r

    def test_an_obstacle_blocks_its_layer_and_the_search_steps_a_pitch_round_it(self):
        r = self.router()
        with self.assertRaisesRegex(RouteError, "not free"):
            r.trunk("a", 100.0, 100.0, 150.0)
        # the search tries the preference, then -pitch, then +pitch
        with self.assertRaisesRegex(RouteError, "no free column"):
            r.column("a", 100.0, 150.0, 100.0, steps=0)
        self.assertEqual(r.column("a", 100.0, 150.0, 100.0), gm.snap(100.0 - gm.TOP_PITCH_UM))
        with self.assertRaisesRegex(RouteError, "no free track"):
            r.track("a", 30.0, 290.0, 200.0, steps=0)
        self.assertEqual(r.track("a", 30.0, 290.0, 200.0), gm.snap(200.0 - gm.TOP_PITCH_UM))

    def test_obstacles_are_per_layer(self):
        r = self.router()
        r.trunk("a", 50.0, 100.0, 150.0)          # met4, over the met3 obstacle
        r.spine("a", 100.0, 10.0, 300.0)          # met3, over the met4 obstacle
        self.assertEqual(len(r.obstacles[L_MET4]), 1)
        self.assertEqual(len(r.obstacles[L_MET3]), 1)

    def test_the_router_keeps_its_own_nets_apart_and_allows_its_own_overlap(self):
        r = self.router()
        r.spine("a", 100.0, 10.0, 100.0)
        r.spine("a", 100.0, 80.0, 120.0)           # same net, real overlap: one polygon
        with self.assertRaises(RouteError):
            r.spine("a", 100.0, 120.6, 140.0)      # same net, a 0.11 um gap: a notch
        with self.assertRaises(RouteError):
            r.spine("b", 100.2, 10.0, 300.0)       # another net within 0.30 um
        r.spine("b", 100.9, 10.0, 300.0)

    def test_a_ladder_from_a_met3_base_draws_only_the_via3_and_the_met4_pad(self):
        r = self.router()
        r.ladder("a", 10.0, 10.0, base="met3")
        layers = Counter(layer for layer, _rect in r.shapes)
        self.assertEqual(layers, {L_VIA3: 1, L_MET4: 1})
        self.assertEqual(r.via3_cuts, [("a", 10.0, 10.0)])
        r.ladder("a", 10.0, 10.0, top=L_MET3)
        self.assertEqual(Counter(layer for layer, _rect in r.shapes)[L_MET1], 1)

    def test_ties_skip_the_nets_own_nearby_cut_and_refuse_another_nets(self):
        r = self.router()
        r.tie("a", 10.0, 10.0)
        r.tie("a", 10.2, 10.1)                      # within a wire width: skipped
        self.assertEqual(len(r.via3_cuts), 1)
        with self.assertRaisesRegex(RouteError, "within a wire width of another net's"):
            r.tie("b", 10.3, 10.0)

    def test_a_pad_carries_its_label_and_a_ring_tie_does_not(self):
        r = self.router()
        r.pad("vdda", 10.0, 10.0)
        self.assertEqual(r.labels, [(gm.L_MET1_PIN, "vdda", 10.0, 10.0)])
        r.pad("vssa", 10.0, 20.0, mcon=True, label=False)
        self.assertEqual(len(r.labels), 1)
        self.assertEqual(Counter(layer for layer, _rect in r.shapes)[L_MCON], 1)


class CommittedFloorplan(unittest.TestCase):
    """The stream and its evidence against DR-004 and against each other."""

    def test_every_cell_sits_in_the_stream_where_the_summary_says(self):
        layout = top_layout()
        placed = dict(layout.cells[gm.TOP_CELL].instances)
        for cid, cell in SUMMARY["cells"].items():
            name = f"{cid}__{cell['cell']}"
            self.assertIn(name, placed, cid)
            want = gs.Transform.gds(cell["origin_um"]["x"], cell["origin_um"]["y"],
                                    reflect=(cell["orientation"] == "mirror_y"))
            got = placed[name]
            self.assertEqual((got.a, got.b, got.c, got.d), (want.a, want.b, want.c, want.d), cid)
            self.assertAlmostEqual(got.tx * layout.dbu_um, want.tx, places=6, msg=cid)
            self.assertAlmostEqual(got.ty * layout.dbu_um, want.ty, places=6, msg=cid)
        self.assertIn("guardring__GUARDRING", placed)
        self.assertEqual(sum(1 for n in placed if n.startswith("route__")), 1)
        self.assertEqual({c["orientation"] for c in SUMMARY["cells"].values()},
                         {"none", "mirror_y"})

    def test_the_tops_own_labels_are_the_ten_ports_at_the_summary_pins(self):
        layout = top_layout()
        route_cell = gm.top_route_cell(HERE)
        own = {t[2]: (t[3], t[4]) for t in gs.labels(layout, route_cell)
               if (t[0], t[1]) == gm.L_MET1_PIN}
        self.assertEqual(sorted(own), sorted(PORTS))
        for port, pin in SUMMARY["pins"].items():
            self.assertEqual(own[port], (pin["x_um"], pin["y_um"]), port)

    def test_the_floorplan_function_reproduces_the_summary(self):
        cells = {}
        for cid, cell in SUMMARY["cells"].items():
            c = gm.Cell(cid, HERE / "x.gds", cell["cell"], cell["orientation"],
                        (0.0, 0.0), {})
            c.bbox = dict(cell["bbox_um"])
            cells[cid] = c
        fp = gm.floorplan(cells)
        self.assertEqual(fp["core"], SUMMARY["floorplan_um"]["core_um"])
        self.assertEqual(fp["x_west"], SUMMARY["floorplan_um"]["pin_columns_um"]["west"])
        self.assertEqual(fp["x_east"], SUMMARY["floorplan_um"]["pin_columns_um"]["east"])
        self.assertEqual(fp["y_south"], SUMMARY["floorplan_um"]["pin_rows_um"]["south"])
        # the channel is the free band between the two integrators
        ch = SUMMARY["floorplan_um"]
        self.assertAlmostEqual(ch["channel_y_um"][1] - ch["channel_y_um"][0], ch["channel_height"])
        self.assertEqual(cells["xi2"].bbox["y1"], ch["channel_y_um"][0])
        self.assertEqual(cells["xi1"].bbox["y0"], ch["channel_y_um"][1])

    def test_cells_do_not_overlap(self):
        boxes = list(SUMMARY["cells"].values())
        for i, a in enumerate(boxes):
            for b in boxes[i + 1:]:
                ba, bb = a["bbox_um"], b["bbox_um"]
                self.assertFalse(ba["x0"] < bb["x1"] and bb["x0"] < ba["x1"]
                                 and ba["y0"] < bb["y1"] and bb["y0"] < ba["y1"],
                                 (a["cell"], b["cell"]))

    def test_xi1_is_the_cell_farthest_from_the_decimator_edge(self):
        """DR-004 item 3: the first integrator on the side far from the
        digital block.  The decimator is reserved the south edge."""
        fp = SUMMARY["floorplan_um"]
        self.assertEqual(fp["decimator_side"], "south")
        y_edge = fp["core_um"]["y0"]
        distance = {cid: c["bbox_um"]["y0"] - y_edge for cid, c in SUMMARY["cells"].items()}
        self.assertEqual(min(distance, key=distance.get), "xi2")
        self.assertEqual(max(distance, key=distance.get), "xi1")
        # xi2 and the whole channel lie between xi1 and that edge
        self.assertGreater(distance["xi1"], 400.0)
        self.assertLess(distance["xi2"], 10.0)

    def test_bs_and_clk_leave_through_the_decimator_facing_edge(self):
        pins = SUMMARY["pins"]
        south = SUMMARY["floorplan_um"]["pin_rows_um"]["south"]
        for port in ("bs", "clk"):
            self.assertEqual(pins[port]["edge"], "south", port)
            self.assertEqual(pins[port]["y_um"], south, port)
            self.assertGreater(pins[port]["x_um"], SUMMARY["cells"]["xi2"]["bbox_um"]["x1"])
        self.assertEqual(sorted(p for p, v in pins.items() if v["edge"] == "south"), ["bs", "clk"])
        # every other port enters from the west: the supplies, the references,
        # the bias and the input, with vssa on the ring's west tie
        west = {p for p, v in pins.items() if v["edge"] == "west"}
        self.assertEqual(west, {"vdda", "vssa", "vinp", "vinn", "vrefp", "vrefn", "vcm", "ibias"})
        self.assertEqual(pins["vssa"].get("ring_tie"), "TAP_W")
        self.assertEqual(pins["vssa"]["x_um"], RING["guard_ring"]["taps_um"]["TAP_W"][0])

    def test_the_clock_generator_sits_between_the_integrators_it_drives(self):
        """DR-004 item 4: beside the switches it drives, on the analog rails."""
        cells, fp = SUMMARY["cells"], SUMMARY["floorplan_um"]
        clk = cells["xclk"]["bbox_um"]
        self.assertGreaterEqual(clk["y0"], fp["channel_y_um"][0])
        self.assertLessEqual(clk["y1"], fp["channel_y_um"][1])
        self.assertAlmostEqual(fp["channel_y_um"][1] - clk["y1"], fp["cell_margin"])
        for cid in ("xclk", "xcmp", "latch"):
            self.assertEqual(cells[cid]["ports"]["vdda"]["net"], "vdda", cid)
            self.assertEqual(cells[cid]["ports"]["vssa"]["net"], "vssa", cid)
        for phase in gm.PHASES:
            # each phase reaches both integrators and its generator; phi1 is
            # also the comparator's clock
            self.assertEqual(len(SUMMARY["nets"][phase]["landings"]), 4 if phase == "phi1" else 3,
                             phase)
            self.assertEqual({e["cell"] for e in SUMMARY["nets"][phase]["landings"][:2]}
                             | {e["cell"] for e in SUMMARY["nets"][phase]["landings"][1:2]},
                             {"xi2", "xi1"})

    def test_the_bitstream_and_clock_reach_the_south_edge_without_crossing_a_cell(self):
        """Both run east along the channel's top band, then south down the
        strip beside the integrators: no met3/met4 of either integrator is
        east of the strip's west end."""
        integrator = gs.read_layout(HERE / gm.CELL_STREAMS["xi1"][0])
        east_most = 0.0
        for cid, cell in SUMMARY["cells"].items():
            if not cid.startswith("xi"):
                continue
            tr = gs.Transform.gds(cell["origin_um"]["x"], cell["origin_um"]["y"],
                                  reflect=(cell["orientation"] == "mirror_y"))
            east_most = max(east_most, max(x1 for _l, _d, _x0, _y0, x1, _y1
                                           in gs.flatten(integrator, cell["cell"], tr)))
        strip_west = min(min(t["x_um"] for t in SUMMARY["nets"][n]["trunks"] if t["y_um"][0] < 100.0)
                         for n in ("bs", "clk"))
        self.assertLess(east_most, strip_west - gm.TOP_W_UM / 2 - gm.TOP_SPACE_UM)
        self.assertGreater(strip_west - gm.TOP_W_UM / 2,
                           SUMMARY["cells"]["xi2"]["bbox_um"]["x1"] + 2.0)
        for net in ("bs", "clk"):
            over = SUMMARY["nets"][net]["met3_met4_over_cell_um"]
            self.assertFalse([c for c in over if c.startswith("xi")], net)
            self.assertEqual(len(SUMMARY["nets"][net]["landings"]), 1)

    def test_nothing_is_on_the_digital_rails(self):
        """DR-004 item 1: this block is on vdda/vssa only."""
        self.assertFalse(DIGITAL_RAILS & set(SUMMARY["nets"]))
        texts = {t[2].lower() for t in gs.labels(top_layout(), gm.TOP_CELL)}
        self.assertFalse(DIGITAL_RAILS & texts)
        self.assertEqual(set(SUMMARY["nets"]), set(gm.NET_ORDER))
        self.assertEqual({p["net"] for c in SUMMARY["cells"].values() for p in c["ports"].values()},
                         set(gm.NET_ORDER))

    def test_every_landing_is_a_port_of_its_cell_on_the_schematic_net(self):
        wiring = design()["wiring"]
        for cid, cell in SUMMARY["cells"].items():
            self.assertEqual(set(cell["ports"]), set(wiring[cid]), cid)
            for port, info in cell["ports"].items():
                self.assertEqual(info["net"], wiring[cid][port], (cid, port))
                x0, y0, x1, y1 = (cell["bbox_um"][k] for k in ("x0", "y0", "x1", "y1"))
                lx, ly = info["landing_um"]
                self.assertTrue(x0 <= lx <= x1 and y0 <= ly <= y1, (cid, port))
                # a run landing (the integrator's voutp/voutn) starts at the
                # cell's own met3 and climbs one via; every other climbs three
                run = set(info["pad_sides_um"]) == {"70/20", "71/20"}
                self.assertEqual(info["via_count"], 1 if run else 3, (cid, port))
                # RUN_LANDINGS names xi1 only because both integrators share
                # xi1's probe frame
                self.assertEqual(run, cid.startswith("xi") and ("xi1", port) in gm.RUN_LANDINGS,
                                 (cid, port))

    def test_the_guard_ring_is_closed_tied_and_the_check_discriminates(self):
        self.assertTrue(RING["pass"])
        self.assertEqual(RING["tie"]["status"], "tied")
        self.assertEqual(RING["negative_control"]["status"], "broken")
        self.assertEqual(RING["guard_ring"]["ties"], list(gm.RING_TIES))
        self.assertEqual(RING["guard_ring"]["tied_to"], "vssa")
        self.assertEqual(RING["guard_ring"]["not_tied"], ["TAP_E"])
        for check in RING["checks"].values():
            self.assertEqual(check["status"], "continuous")
        core = SUMMARY["floorplan_um"]["core_um"]
        ring = RING["guard_ring"]["bbox_um"]
        self.assertLess(ring["x0"], core["x0"])
        self.assertLess(ring["y0"], core["y0"])
        self.assertGreater(ring["x1"], core["x1"])
        self.assertGreater(ring["y1"], core["y1"])
        inner = RING["guard_ring"]["inner_um"]
        self.assertEqual(inner, [round(core["x0"] - gm.RING_PAD_UM, 3), round(core["y0"] - gm.RING_PAD_UM, 3),
                                 round(core["x1"] + gm.RING_PAD_UM, 3), round(core["y1"] + gm.RING_PAD_UM, 3)])

    def test_no_evidence_file_names_the_scratch_directory(self):
        """The emitted klt reports name the committed stream, not the
        per-run scratch directory the flow read it from."""
        for name in ("drc.report.json", "ring-check.report.json", "extract-device-count.json",
                     "route-summary.json"):
            text = (HERE / name).read_text()
            # the comparator's cell name is `gen_compose_0`, so match the
            # scratch directory itself, not the `_gen` substring
            self.assertNotIn(gm.SCRATCH_STREAM, text, name)
            self.assertNotIn("analog/_gen/", text, name)
            self.assertNotIn("/tmp/", text, name)
        self.assertEqual(DRC["file"], {"path": "layout/analog/modulator.gds", "scope": "repo"})
        self.assertEqual(DRC["provenance"]["input"]["content_hash"],
                         "sha256:" + sha256_of(HERE / "modulator.gds"))
        for check in (*RING["checks"].values(),):
            self.assertEqual(check["file"]["path"], "layout/analog/modulator.gds")
            self.assertEqual(check["provenance"]["input"]["content_hash"],
                             DRC["provenance"]["input"]["content_hash"])

    def test_the_environment_is_the_pinned_one(self):
        pin = (REPO / ".github" / "klt-version").read_text().strip()
        prov = DRC["provenance"]
        self.assertEqual(prov["klt_version"], pin)
        self.assertEqual(prov["klt_reinstall_spec"], f"klayout-tools=={pin}")
        for tool in (EXTRACT["tool"],):
            self.assertEqual(tool["klt"], pin)
            self.assertEqual(tool["klayout"], prov["klayout_version"])
        self.assertEqual(EXTRACT["cell_streams"]["xcmp"]["sha256"], gm.CELL_STREAMS["xcmp"][2])

    def test_the_drc_verdict_is_the_vendored_comparators_own(self):
        """The assembly adds no violation of its own, and the vendored
        comparator has none alone under this deck (DR-003: imported by pin,
        never edited)."""
        self.assertEqual(DRC["own_violation_count"], 0)
        vendored = DRC["vendored_comparator"]
        self.assertEqual(DRC["violation_count"], vendored["violations_in_the_assembly"])
        self.assertEqual(DRC["violation_count"], vendored["violations_alone_under_this_deck"])
        self.assertEqual(sum(vendored["rule_counts_alone"].values()), DRC["violation_count"])
        self.assertEqual(EXTRACT["latch"]["drc"]["violation_count"], 0)

    def test_the_item2_envelope_pins_the_committed_stream_and_the_manifest_cites_it(self):
        """T1 item 2 (analog): the envelope pins the stream by path and
        sha256, names the regeneration check and the hash a re-run produced,
        and the manifest and the verdict of record cite it by that hash."""
        digest = "sha256:" + sha256_of(HERE / "modulator.gds")
        env = json.loads((REPO / "design/attest/item2-analog-envelope.json").read_text())
        self.assertEqual(env["t1_item"], 2)
        self.assertEqual(env["status"], "pass")
        self.assertEqual(env["source"], "layout/analog/modulator.gds")
        self.assertEqual(env["provenance"]["input"],
                         {"path": {"path": "layout/analog/modulator.gds", "scope": "repo"},
                          "content_hash": digest})
        self.assertEqual(env["provenance"]["regeneration"],
                         {"generator": "python3 layout/analog/gen_modulator.py --check",
                          "regenerated_hash": digest})
        self.assertTrue(all(check["passed"] for check in env["attestation"]["checks"]))
        top = next(c for c in env["attestation"]["checks"] if c["check"] == "top_cell_non_empty")
        self.assertEqual(top["top_cells"], [gm.TOP_CELL])
        self.assertEqual(env["provenance"]["klt_version"],
                         (REPO / ".github" / "klt-version").read_text().strip())
        manifest = json.loads((REPO / "manifests/sky130-sigma-delta-adc.json").read_text())
        self.assertEqual(manifest["evidence"]["2.analog"],
                         {"file": "design/attest/item2-analog-envelope.json", "content_hash": digest})
        verdict = json.loads((REPO / "manifests/sky130-sigma-delta-adc.signoff.json").read_text())
        row = next(i for i in verdict["items"] if i["id"] == 2 and i["partition"] == "analog")
        self.assertEqual((row["status"], row["reason"]), ("met", None))
        binding = row["citation"]["artifact_binding"]
        self.assertEqual(binding["path"], {"path": "layout/analog/modulator.gds", "scope": "repo"})
        self.assertEqual(binding["content_hash"], digest)
        self.assertTrue(binding["input_verified"])
        self.assertTrue(row["citation"]["input_verified"])
        self.assertEqual(binding["regeneration"]["executed_by_klt"], False)
        # the stream the DRC evidence hashed is the stream the envelope pins
        self.assertEqual(DRC["provenance"]["input"]["content_hash"], digest)
