"""Tests for the clkgen layout generator's own logic. Run:

    python3 -I -m unittest discover -s layout/analog/clkgen -p 'test_*.py'

The netlist reader has its own module (``test_clkgen_netlist.py``); this one
pins what ``gen_clkgen.py`` adds on top of it -- the netlist-to-blocks
mapping, the floorplan invariants the router relies on, and the two evidence
checks -- without a PDK or a ``klt``: the ``klt gen`` reports ``place()``
reads are synthesised from the ``mos_array`` geometry the generator was built
against.  The klt-backed assertions (DRC clean, device count, byte-exact
``--check``) are the generator's own, run when it regenerates the stream.
"""
import unittest
import unittest.mock
from collections import Counter

import gen_clkgen as g
from clkgen_netlist import VDD, VSS, NetlistError


def fake_report(device, fingers_widen=True):
    """A `klt gen mos_array` report for one device, in the generator's own
    frame (klt 0.10.0, sky130A): S west, D east, G north of the diffusion."""
    nfet = device.model == "nfet"
    x0 = -0.125 if nfet else -0.15
    d_x = 0.88 + (device.l_um - 0.15)
    w = device.w_um
    if device.m > 1 and fingers_widen:
        # a parallel N-finger unit: S rail at the bottom, D rail at the top,
        # gate comb above it; the unit grows east with the finger count
        x1 = 0.125 + 0.5 * (device.m + 1) - 0.25 * (device.m == 2)
        return {"bbox_um": {"x0": x0, "y0": -0.15 if not nfet else 0.0,
                            "x1": x1, "y1": w + 2.76},
                "ports": [
                    {"name": "U0_S", "layer": {"layer": 67, "datatype": 20},
                     "x_um": 0.21, "y_um": 0.21, "width_um": 0.42, "direction_deg": 180},
                    {"name": "U0_D", "layer": {"layer": 67, "datatype": 20},
                     "x_um": x1 - 0.36, "y_um": w + 1.43, "width_um": 0.42, "direction_deg": 0},
                    {"name": "U0_G", "layer": {"layer": 67, "datatype": 20},
                     "x_um": (x0 + x1) / 2, "y_um": w + 2.25, "width_um": 0.42,
                     "direction_deg": 90},
                ]}
    return {"bbox_um": {"x0": x0, "y0": -0.15, "x1": d_x + 0.335, "y1": w + 0.97},
            "ports": [
                {"name": "U0_S", "layer": {"layer": 67, "datatype": 20},
                 "x_um": 0.21, "y_um": w / 2, "width_um": w, "direction_deg": 180},
                {"name": "U0_D", "layer": {"layer": 67, "datatype": 20},
                 "x_um": d_x, "y_um": w / 2, "width_um": w, "direction_deg": 0},
                {"name": "U0_G", "layer": {"layer": 67, "datatype": 20},
                 "x_um": 0.545, "y_um": w + 0.76, "width_um": 0.42, "direction_deg": 90},
            ]}


def placed_devices():
    """The real netlist's devices as blocks with fake reports, placed."""
    _ports, devices, gates, _nets = g.read_schematic()
    blocks = g.layout_blocks(gates)
    for block in blocks.values():
        block.report = fake_report(block.device)
    return devices, gates, blocks, g.place(blocks)


def near(a, b, tol=1e-6):
    return abs(a - b) <= tol


class SchematicTables(unittest.TestCase):
    def setUp(self):
        self.ports, self.devices, self.gates, self.nets = g.read_schematic()

    def test_the_netlist_is_what_the_tables_were_written_for(self):
        self.assertEqual(len(self.gates), 18)
        self.assertEqual(len(self.devices), 42)
        self.assertEqual(len(self.nets), 24)
        self.assertEqual(self.ports,
                         ["vdda", "vssa", "clk", "phi1", "phi1b", "phi1e", "phi2"])

    def test_gate_order_and_net_order_match_the_netlist(self):
        self.assertEqual(sorted(g.GATE_ORDER), sorted(self.gates))
        self.assertEqual(len(g.GATE_ORDER), len(set(g.GATE_ORDER)))
        self.assertEqual(sorted(g.NET_ORDER), sorted(self.nets))
        self.assertEqual(len(g.NET_ORDER), len(set(g.NET_ORDER)))

    def test_supplies_are_routed_last_and_series_nodes_first(self):
        self.assertEqual(g.NET_ORDER[-2:], ("vssa", "vdda"))
        self.assertEqual(set(g.NET_ORDER[:3]), {"Ncore1_m", "Nphi1_m", "Ncore2_m"})

    def test_phase_outputs_and_clk_pad_gate_are_gates(self):
        for net in g.PHASE_OUTPUTS:
            self.assertEqual(self.gates[net].kind, "inv", net)
        self.assertIn("clk", self.gates[g.CLK_PAD_GATE].inputs)
        self.assertEqual(set(g.PHASE_OUTPUTS) | {g.CLK_NET, VDD, VSS},
                         set(self.ports))

    def test_a_gate_order_that_drifted_from_the_netlist_is_refused(self):
        stale = list(g.GATE_ORDER)[:-1] + ["not_a_gate"]
        with unittest.mock.patch.object(g, "GATE_ORDER", stale):
            with self.assertRaisesRegex(NetlistError, "GATE_ORDER"):
                g.read_schematic()

    def test_a_net_order_that_drifted_from_the_netlist_is_refused(self):
        stale = list(g.NET_ORDER)[:-1] + ["not_a_net"]
        with unittest.mock.patch.object(g, "NET_ORDER", stale):
            with self.assertRaisesRegex(NetlistError, "NET_ORDER"):
                g.read_schematic()


class BlocksFromTheNetlist(unittest.TestCase):
    def setUp(self):
        _ports, self.devices, self.gates, _nets = g.read_schematic()
        self.blocks = g.layout_blocks(self.gates)

    def test_one_block_per_netlist_device_line(self):
        self.assertEqual(len(self.blocks), 42)
        by_name = {d.name: d for d in self.devices}
        for block_id, b in self.blocks.items():
            self.assertEqual(block_id, by_name[b.device.name].name[1:].lower())
            self.assertEqual(b.orientation,
                             g.PFET_ORIENTATION if b.device.model == "pfet" else g.NONE)

    def test_m_is_drawn_as_fingers(self):
        """`m=N` is N parallel devices, which an N-finger parallel
        `mos_array` is; the integrator draws its own mult=4 inverters the
        same way."""
        for b in self.blocks.values():
            p = g.mos_params(b.device)
            self.assertEqual(p["fingers"], b.device.m, b.block_id)
            self.assertEqual((p["w_um"], p["l_um"], p["flavor"]),
                             (b.device.w_um, b.device.l_um, b.device.model))
            self.assertEqual((p["rows"], p["cols"], p["dummy"]), (1, 1, 0))
            self.assertTrue(p["gate_contact"])
        fingers = sorted(g.mos_params(b.device)["fingers"] for b in self.blocks.values())
        self.assertEqual(fingers.count(2), 4)
        self.assertEqual(fingers.count(3), 2)
        self.assertEqual(fingers.count(4), 2)

    def test_an_inverters_ports_are_rail_gate_output(self):
        nets = self.blocks["ickb_n"].nets
        self.assertEqual(nets, {"U0_S": VSS, "U0_D": "clkb", "U0_G": "clk"})
        nets = self.blocks["iphi2_p"].nets
        self.assertEqual(nets, {"U0_S": VDD, "U0_D": "phi2", "U0_G": "c2a"})

    def test_a_nor2s_pull_downs_share_output_and_rail_and_split_the_inputs(self):
        a, b = self.blocks["ncore1_na"], self.blocks["ncore1_nb"]
        self.assertEqual((a.nets["U0_D"], a.nets["U0_S"]), ("core1", VSS))
        self.assertEqual((b.nets["U0_D"], b.nets["U0_S"]), ("core1", VSS))
        self.assertEqual({a.nets["U0_G"], b.nets["U0_G"]}, {"clkb", "p2d"})

    def test_a_nor2s_stack_reads_rail_mid_out_west_to_east(self):
        """The rail-side pFET's drain and the output-side one's source are
        both the series node, so the two facing pads join across the gap."""
        for out, mid in (("core1", "Ncore1_m"), ("core2", "Ncore2_m"), ("n1", "Nphi1_m")):
            rail_dev, load_dev = self.gates[out].pull_up
            rail, load = self.blocks[g.block_id_of(rail_dev)], self.blocks[g.block_id_of(load_dev)]
            self.assertEqual(rail.nets, {"U0_S": VDD, "U0_D": mid, "U0_G": rail.nets["U0_G"]})
            self.assertEqual(load.nets["U0_S"], mid)
            self.assertEqual(load.nets["U0_D"], out)
            self.assertEqual({rail.nets["U0_G"], load.nets["U0_G"]},
                             set(self.gates[out].inputs))
            self.assertEqual(rail_dev.other(VDD), mid)
            self.assertEqual(load_dev.other(out), mid)
        self.assertEqual(g.series_node(self.gates["n1"]), "Nphi1_m")

    def test_block_of_finds_an_inverters_one_block_of_a_flavour(self):
        drain = g.block_of(self.blocks, "phi1", "pfet")
        self.assertEqual(drain.block_id, "iphi1_p")
        self.assertEqual(g.block_of(self.blocks, "clkb", "nfet").block_id, "ickb_n")
        with self.assertRaises(g.RouteError):
            g.block_of(self.blocks, "core1", "nfet")


#: The latch row the modulator's top level lays out through this generator
#: (issue #29): a NAND2 the reader admits only on request, and an inverter
#: fed from it.  Both ports of the row are non-rail nets, as in the latch.
LATCH_TEXT = (
    ".subckt t vdda vssa a b y z\n"
    "XNq_na vssa a nq_m vssa sky130_fd_pr__nfet_01v8 L=0.15 W=2 nf=1 m=1\n"
    "XNq_nb nq_m b y vssa sky130_fd_pr__nfet_01v8 L=0.15 W=2 nf=1 m=1\n"
    "XNq_pa vdda a y vdda sky130_fd_pr__pfet_01v8 L=0.15 W=2 nf=1 m=1\n"
    "XNq_pb vdda b y vdda sky130_fd_pr__pfet_01v8 L=0.15 W=2 nf=1 m=1\n"
    "XIz_n z y vssa vssa sky130_fd_pr__nfet_01v8 L=0.15 W=2 nf=1 m=1\n"
    "XIz_p vdda y z vdda sky130_fd_pr__pfet_01v8 L=0.15 W=2 nf=1 m=1\n"
    ".ends\n"
)


def latch_row(gate_order=("y", "z")):
    """The latch row's gates, blocks (with fake reports) and placed origins,
    in ``gate_order`` (a row that is not this cell's names its own order)."""
    from clkgen_netlist import build_gates, parse_netlist
    gates = {gate.out: gate for gate in build_gates(parse_netlist(LATCH_TEXT), allow_nand=True)}
    blocks = g.layout_blocks(gates, gate_order)
    for block in blocks.values():
        block.report = fake_report(block.device)
    return gates, blocks, g.place(blocks, gate_order)


class LatchRow(unittest.TestCase):
    """What the modulator's latch asks of this generator (issue #29)."""

    def test_a_nand2_pull_down_reads_rail_mid_out_west_to_east(self):
        """The mirror image of the NOR2 stack: the rail-side nFET's drain
        and the output-side one's source are both the series node."""
        gates, blocks, _extents = latch_row()
        self.assertEqual(gates["y"].kind, "nand2")
        rail_dev, load_dev = gates["y"].pull_down
        rail, load = blocks[g.block_id_of(rail_dev)], blocks[g.block_id_of(load_dev)]
        self.assertEqual(rail.nets["U0_S"], VSS)
        self.assertEqual(rail.nets["U0_D"], "nq_m")
        self.assertEqual(load.nets["U0_S"], "nq_m")
        self.assertEqual(load.nets["U0_D"], "y")
        self.assertEqual({rail.nets["U0_G"], load.nets["U0_G"]}, {"a", "b"})
        self.assertEqual(rail_dev.other(VSS), "nq_m")
        self.assertEqual(load_dev.other("y"), "nq_m")
        for device in gates["y"].pull_up:
            self.assertEqual(blocks[g.block_id_of(device)].nets,
                             {"U0_S": VDD, "U0_D": "y", "U0_G": device.gate})
        # the inverter beside it is untouched by the NAND path
        self.assertEqual(blocks[g.block_id_of(gates["z"].pull_down[0])].nets,
                         {"U0_S": VSS, "U0_D": "z", "U0_G": "y"})

    def test_a_callers_gate_order_drives_left_to_right_placement(self):
        """``layout_blocks``/``place`` take the row's gate order from the
        caller; the default stays this cell's own."""
        gates, blocks, extents = latch_row(["y", "z"])
        self.assertEqual(sorted(blocks), ["iz_n", "iz_p", "nq_na", "nq_nb", "nq_pa", "nq_pb"])
        y_x = min(blocks[g.block_id_of(d)].origin["x"] for d in gates["y"].pull_down)
        z_x = min(blocks[g.block_id_of(d)].origin["x"] for d in gates["z"].pull_down)
        self.assertLess(y_x, z_x)
        _gates, blocks, _extents = latch_row(["z", "y"])
        y_x = min(blocks[g.block_id_of(d)].origin["x"] for d in gates["y"].pull_down)
        z_x = min(blocks[g.block_id_of(d)].origin["x"] for d in gates["z"].pull_down)
        self.assertLess(z_x, y_x)
        # an order that is not the netlist's gates is refused by lookup
        with self.assertRaises(KeyError):
            g.layout_blocks(gates, ["y", "elsewhere"])

    def test_a_row_with_a_nand_needs_the_reader_to_admit_it(self):
        from clkgen_netlist import NetlistError, build_gates, parse_netlist
        with self.assertRaisesRegex(NetlistError, "series stack"):
            build_gates(parse_netlist(LATCH_TEXT))


class Orientation(unittest.TestCase):
    def test_mirror_y_flips_top_to_bottom_only(self):
        self.assertEqual(g.orient_xy(1.5, -2.0, g.NONE), (1.5, -2.0))
        self.assertEqual(g.orient_xy(1.5, -2.0, g.PFET_ORIENTATION), (1.5, 2.0))
        bb = g.orient_bbox({"x0": -0.15, "y0": -0.15, "x1": 1.24, "y1": 3.27},
                           g.PFET_ORIENTATION)
        self.assertEqual(bb, {"x0": -0.15, "y0": -3.27, "x1": 1.24, "y1": 0.15})

    def test_mirror_y_turns_a_north_facing_gate_pad_south(self):
        self.assertEqual(g._DIR_MAP[g.PFET_ORIENTATION][90], 270)
        self.assertEqual(g._DIR_MAP[g.PFET_ORIENTATION][270], 90)
        for d in (0, 180):
            self.assertEqual(g._DIR_MAP[g.PFET_ORIENTATION][d], d)
            self.assertEqual(g._DIR_MAP[g.NONE][d], d)

    def test_ink_lands_on_the_grids_quarter_points(self):
        for x in (0.0, 0.1, 0.25, 0.26, 0.7, 2.5, 13.33, 140.005):
            y = g.ink(x)
            self.assertGreaterEqual(y + 1e-9, x)
            self.assertLess(y - x, g.COL_UM + 1e-9)
            self.assertTrue(near((y - 0.25) / g.COL_UM, round((y - 0.25) / g.COL_UM)),
                            f"ink({x}) = {y}")
        self.assertTrue(near(g.ink(0.25), 0.25))
        self.assertTrue(near(g.ink(0.2500001), 0.75))


class Floorplan(unittest.TestCase):
    def setUp(self):
        self.devices, self.gates, self.blocks, self.extents = placed_devices()
        self.nfets = [b for b in self.blocks.values() if b.device.model == "nfet"]
        self.pfets = [b for b in self.blocks.values() if b.device.model == "pfet"]

    def test_every_source_port_sits_on_a_column_quarter_point(self):
        """The property the whole column plan rests on: S at 0.25 + 0.5k puts
        G 0.335 um and D 0.67 um (single finger) or further east of it, each
        nearer a different 0.5 um column than its neighbour."""
        for b in self.blocks.values():
            s_x, _s_y = b.port_xy("U0_S")
            k = (s_x - 0.25) / g.COL_UM
            self.assertTrue(near(k, round(k)), f"{b.block_id}: U0_S at {s_x}")

    def test_gate_pads_face_the_signal_channel_from_both_rows(self):
        for b in self.nfets:
            self.assertGreater(b.port_xy("U0_G")[1], b.port_xy("U0_S")[1], b.block_id)
            self.assertTrue(near(b.bbox["y1"], self.extents["channels"]["signal"][0]),
                            f"{b.block_id} is not aligned on the nFET row's top")
        for b in self.pfets:
            self.assertLess(b.port_xy("U0_G")[1], b.port_xy("U0_S")[1], b.block_id)
            self.assertEqual(b.ports()[2]["direction_deg"], 270, b.block_id)
            self.assertTrue(near(b.bbox["y0"], self.extents["channels"]["signal"][1]),
                            f"{b.block_id} is not aligned on the pFET row's bottom")

    def test_the_three_channels_and_two_rows_stack_in_order(self):
        ch = self.extents["channels"]
        self.assertEqual(ch["vssa"], (0.0, g.CH_BOTTOM_UM))
        self.assertTrue(near(ch["signal"][0] - ch["vssa"][1], max(
            b.bbox["y1"] - b.bbox["y0"] for b in self.nfets)))
        self.assertTrue(near(ch["signal"][1] - ch["signal"][0], g.CH_MIDDLE_UM))
        self.assertTrue(near(ch["vdda"][0] - ch["signal"][1], max(
            b.bbox["y1"] - b.bbox["y0"] for b in self.pfets)))
        self.assertTrue(near(ch["vdda"][1] - ch["vdda"][0], g.CH_TOP_UM))
        nf, pf = self.extents["nfet_row"], self.extents["pfet_row"]
        self.assertTrue(near(pf[0] - nf[0], g.PFET_SHIFT_UM, 0.5))

    def test_no_two_blocks_of_a_row_overlap_and_the_gaps_hold(self):
        for row in (self.nfets, self.pfets):
            xs = sorted((b.bbox["x0"], b.bbox["x1"], b) for b in row)
            for (x0, x1, b), (x0n, x1n, bn) in zip(xs, xs[1:]):
                self.assertGreaterEqual(x0n - x1, g.BLOCK_GAP_UM - 1e-9,
                                        f"{b.block_id} / {bn.block_id}")
                self.assertLessEqual(x0, x1)

    def test_gates_run_left_to_right_in_gate_order(self):
        west = {}
        for b in self.blocks.values():
            west[b.gate_out] = min(west.get(b.gate_out, 1e9), b.bbox["x0"])
        order = sorted(west, key=lambda o: west[o])
        self.assertEqual(order, g.GATE_ORDER)

    def test_a_nor2_lays_its_pair_out_in_netlist_order_and_its_stack_rail_first(self):
        self.assertLess(self.blocks["ncore1_na"].bbox["x1"],
                        self.blocks["ncore1_nb"].bbox["x0"])
        rail, load = self.blocks["ncore1_pa"], self.blocks["ncore1_pb"]
        self.assertLess(rail.bbox["x1"], load.bbox["x0"])
        self.assertLess(rail.port_xy("U0_D")[0], load.port_xy("U0_S")[0])
        self.assertLess(load.port_xy("U0_S")[0] - rail.port_xy("U0_D")[0], 2.5)

    def test_phase_output_inverters_are_the_widest_blocks_of_their_rows(self):
        for flavour, widest in (("nfet", "iphi2_n"), ("pfet", "iphi2_p")):
            row = self.nfets if flavour == "nfet" else self.pfets
            w = {b.block_id: b.bbox["x1"] - b.bbox["x0"] for b in row}
            self.assertEqual(max(w, key=w.get), widest)


class Evidence(unittest.TestCase):
    def test_count_check_passes_on_the_two_bases(self):
        _p, devices, _g, _n = g.read_schematic()
        raw = Counter({"sky130_fd_pr__nfet_01v8": 28, "sky130_fd_pr__pfet_01v8": 28})
        merged = Counter({"sky130_fd_pr__nfet_01v8": 21, "sky130_fd_pr__pfet_01v8": 21})
        ok, tally = g.count_check(raw, merged, devices)
        self.assertTrue(ok)
        self.assertEqual(tally["expected_lines"]["total"], 42)
        self.assertEqual(tally["expected_drawn"]["total"], 56)
        self.assertEqual(tally["unexpected_models"], [])

    def test_count_check_fails_when_m_was_not_drawn(self):
        """42 raw transistors is the issue body's premise: a layout that drew
        one device per X line would pass a merged-only check and still be
        missing 14 units of drive."""
        _p, devices, _g, _n = g.read_schematic()
        raw = Counter({"sky130_fd_pr__nfet_01v8": 21, "sky130_fd_pr__pfet_01v8": 21})
        merged = Counter(raw)
        ok, tally = g.count_check(raw, merged, devices)
        self.assertFalse(ok)
        self.assertEqual(tally["found_raw"]["total"], 42)
        self.assertEqual(tally["expected_drawn"]["total"], 56)

    def test_count_check_fails_on_a_short_or_an_unexpected_model(self):
        _p, devices, _g, _n = g.read_schematic()
        raw = Counter({"sky130_fd_pr__nfet_01v8": 28, "sky130_fd_pr__pfet_01v8": 27,
                       "sky130_fd_pr__res_high_po": 1})
        ok, tally = g.count_check(raw, Counter(raw), devices)
        self.assertFalse(ok)
        self.assertEqual(tally["unexpected_models"], ["sky130_fd_pr__res_high_po"])
        self.assertEqual(tally["found_merged"]["pfet_01v8"], 27)

    def test_extract_pin_names_reads_the_pin_header_lines(self):
        # The header parser is layout_common's (#504); this pins that the
        # generator reads it in the default form, the way its report spells
        # `extracted_pins`.
        text = ("* extracted by klt extract\n* cell clkgen\n* pin clk\n* pin vdda\n"
                "X$1 a b c vdda sky130_fd_pr__pfet_01v8 L=0.15 W=1\n* pin phi2\n")
        self.assertEqual(g.extract_pin_names(text), ["clk", "phi2", "vdda"])

    def test_channels(self):
        self.assertEqual(g.channel_of(VSS), "vssa")
        self.assertEqual(g.channel_of(VDD), "vdda")
        self.assertEqual(g.channel_of("clk"), "signal")
        self.assertEqual(g.channel_of("Ncore1_m"), "signal")


class CollectAnchors(unittest.TestCase):
    def test_every_block_yields_one_anchor_per_port_and_no_strap(self):
        """Each pad is its own anchor (one met1 square, one mcon); nothing is
        strapped across a pad row, which is what keeps the via on the pad."""
        _d, _g, blocks, _e = placed_devices()
        anchors, straps, mcons = g.collect_anchors(blocks)
        self.assertEqual(len(anchors), 42 * 3)
        self.assertEqual(len(straps), len(anchors))
        self.assertEqual(len(mcons), len(anchors))
        for net, rect in straps:
            self.assertEqual(rect.x1 - rect.x0, rect.y1 - rect.y0)  # a square
        for a in anchors:
            self.assertEqual((a.plane, a.x0, a.x1), ("met1", a.pad_xs[0], a.pad_xs[-1]))
            self.assertEqual(len(a.ports), 1)
            self.assertIn(a.net, blocks[a.block].nets.values())
        nets = {a.net for a in anchors}
        _p, _d, _g, schematic_nets = g.read_schematic()
        self.assertEqual(nets, set(schematic_nets))

    def test_a_ring_contributes_only_its_west_tap(self):
        block = g.Block("ptapring", g.NONE, {"TAP_W": VSS})
        block.report = {"bbox_um": {"x0": 0.0, "y0": 0.0, "x1": 100.0, "y1": 10.0},
                        "ports": [
                            {"name": f"TAP_{s}", "layer": {"layer": 67, "datatype": 20},
                             "x_um": x, "y_um": y, "width_um": 0.42, "direction_deg": d}
                            for s, x, y, d in (("N", 50.0, 9.79, 90), ("S", 50.0, 0.21, 270),
                                               ("E", 99.79, 5.0, 0), ("W", 0.21, 5.0, 180))]}
        anchors, straps, mcons = g.collect_anchors({"ptapring": block})
        self.assertEqual([(a.net, a.ports) for a in anchors], [(VSS, ["TAP_W"])])
        self.assertEqual(len(straps), 1)
        self.assertEqual(mcons, [(0.21, 5.0)])


if __name__ == "__main__":
    unittest.main()
