"""sim/modulator-pex/make_request.py against its committed files. No EDA tools."""
import json
import pathlib
import re
import sys
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import make_request as mk  # noqa: E402

INCLUDE_RE = re.compile(r"^\s*\.i(?:nclude|nc)\b", re.IGNORECASE)
# The per-clock sample series by name: `sb_`/`s1_`/`s2_` and the clock index.
# This copy is the fixture's own, so the check that the post-layout request
# carries none of them does not depend on how either generator picks its cards.
SAMPLE_RE = re.compile(r"^(sb|s1|s2)_\d{5}$")
PORTS = {"bs", "clk", "ibias", "vcm", "vdda", "vinn", "vinp", "vrefn", "vrefp", "vssa"}
OBSERVED = {"phi1", "o1n", "o1p", "o2n", "o2p"}


def rename(obj):
    if isinstance(obj, dict):
        return {k: rename(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [rename(v) for v in obj]
    if isinstance(obj, str):
        for old, new in mk.NODE_RENAMES.items():
            obj = obj.replace(old, new)
        return obj
    return obj


class GeneratedFiles(unittest.TestCase):
    def test_committed_files_are_what_the_generator_writes(self):
        for name, data in mk.generated().items():
            self.assertEqual((HERE / name).read_bytes(), data, name)

    def test_deck_has_exactly_one_include_directive(self):
        deck = (HERE / mk.DECK).read_text()
        directives = [line for line in deck.splitlines() if INCLUDE_RE.match(line)]
        self.assertEqual(directives, [f'.include "{mk.REFERENCE}"'])

    def test_request_parses_and_names_the_deck(self):
        request = json.loads((HERE / mk.REQUEST).read_text())
        self.assertEqual(request["netlist"], mk.DECK)


class SchematicDut(unittest.TestCase):
    def test_is_the_lvs_reference_with_its_comment_header_and_one_line_changed(self):
        lvs = mk.run_lvs.reference_bytes()
        body = lvs[len(mk.run_lvs.REFERENCE_HEADER):]
        self.assertEqual(body.count(mk.TRAN_SUBCKT), 1)
        self.assertEqual(mk.reference_bytes(),
                         mk.REFERENCE_NOTES.encode() + body.replace(mk.TRAN_SUBCKT, (mk.PEX_SUBCKT + "\n").encode()))

    def test_every_subcircuit_body_is_the_item_1_netlist_s_own(self):
        def cards(text):
            return [c for c in text.splitlines() if c.strip() and not c.startswith("*")]
        lvs = mk.run_lvs.reference_bytes().decode()
        pex = (HERE / mk.REFERENCE).read_text()
        a, b = cards(lvs), cards(pex)
        self.assertEqual(len(a), len(b))
        moved = [(x, y) for x, y in zip(a, b) if x != y]
        self.assertEqual(moved, [(mk.TRAN_SUBCKT.decode().strip(), mk.PEX_SUBCKT)])

    def test_header_declares_the_extracted_order_and_the_line_binds_it_positionally(self):
        self.assertEqual(mk.PEX_SUBCKT.split()[2:], mk.schematic_header())
        nodes = mk.X_LINE.split()[1:-1]
        self.assertEqual(nodes, ["0" if net == "vssa" else net for net in mk.schematic_header()])
        self.assertEqual(mk.X_LINE.split()[0], "Xmod")
        self.assertEqual(mk.X_LINE.split()[-1], mk.TOP)
        self.assertEqual(len(mk.PEX_PINS), 15)
        self.assertEqual(len(set(mk.extracted_header())), 15)

    def test_the_ten_ports_are_there_and_the_rest_are_internal_nets_of_the_top(self):
        nets = set(mk.schematic_header())
        self.assertEqual(nets, PORTS | OBSERVED)
        top = (mk.REPO / "design/modulator/modulator.spice").read_text()
        start = top.index(".subckt modulator ")
        body = top[start:top.index(".ends", start)]
        for net in sorted(nets):
            self.assertRegex(body, rf"(?<![\w.]){re.escape(net)}(?![\w])", net)

    def test_each_declared_label_names_exactly_one_pin(self):
        declared = mk.DECLARED_PINS.split(",")
        self.assertEqual(len(declared), len(set(declared)))
        self.assertEqual(set(declared), PORTS | {"phi1", "VINP", "VINN"})
        for pin, net in mk.PEX_PINS:
            hits = [label for label in pin.split("|") if label in declared]
            self.assertEqual(len(hits), 1, (pin, hits))


class Request(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pex = json.loads((HERE / mk.REQUEST).read_text())
        cls.tran = json.loads((HERE.parent / "modulator-tran" / "request.json").read_text())

    def test_stimulus_corners_and_engine_are_the_transient_bench_s(self):
        for key in ("corners", "analysis", "models", "engine", "backend"):
            self.assertEqual(self.pex[key], self.tran[key], key)
        for key in ("poll_timeout_s", "capacity_wait_s"):
            self.assertEqual(self.pex["batch"][key], self.tran["batch"][key], key)

    def test_measurements_are_the_transient_scalars_observed_at_the_ports(self):
        samples = [m for m in self.tran["measurements"] if SAMPLE_RE.match(m["name"])]
        scalars = [m for m in self.tran["measurements"] if not SAMPLE_RE.match(m["name"])]
        self.assertEqual(len(samples), 3 * mk.tran.N_REC)
        self.assertEqual({m["name"].split("_")[0] for m in samples}, {"sb", "s1", "s2"})
        self.assertEqual(self.pex["measurements"], rename(scalars))
        self.assertEqual(len(self.pex["measurements"]), 22)
        # None of the three per-clock series reaches the post-layout request.
        names = [m["name"] for m in self.pex["measurements"]]
        for tag in ("sb", "s1", "s2"):
            self.assertFalse([n for n in names if n.startswith(tag + "_")], tag)
        self.assertFalse([m for m in self.pex["measurements"] if "spice" in m])

    def test_limits_and_spec_rows_survive(self):
        graded = {m["name"]: (m.get("limits"), m.get("spec_row")) for m in self.pex["measurements"]
                  if m.get("spec_row")}
        self.assertEqual(graded, {"p_ana": ({"max": mk.tran.P_ANA_MAX_W}, "13"),
                                  "o1_swing_pp": ({"max": mk.tran.SWING_MAX_VPP}, "11"),
                                  "o2_swing_pp": ({"max": mk.tran.SWING_MAX_VPP}, "11"),
                                  "phi1_edges": ({"min": 1024, "max": 1024}, "5"),
                                  "bs_edges": ({"min": 1, "max": 1024}, "5")})

    def test_saves_are_the_transient_s_minus_the_two_unobserved(self):
        vs = [rename(v) for v in mk.tran.SAVE_VECTORS if rename(v) not in mk.DROPPED_SAVES]
        self.assertEqual(self.pex["options"]["save_vectors"], vs)
        self.assertFalse(any("xmod." in v for v in vs))

    def test_one_corner_per_job_inside_the_fleet_ceiling(self):
        batch = self.pex["batch"]
        self.assertEqual(batch["max_units_per_job"], 1)
        self.assertEqual(batch["capacity_wait_s"], 600)
        self.assertLessEqual(self.pex["options"]["timeout_s"] + 120, 3600)

    def test_probe_is_the_first_anchor_at_a_short_record(self):
        probe = mk.build_request(n_rec=mk.PROBE_REC, probe=True)
        self.assertEqual(probe["corners"]["units"], self.tran["corners"]["units"][:1])
        t_end = float(probe["analysis"]["args"].split()[1])
        self.assertAlmostEqual(t_end, mk.tran.window(mk.PROBE_REC)[3], places=12)
        self.assertEqual(probe["analysis"]["args"].split()[0], self.tran["analysis"]["args"].split()[0])
        edges = {m["name"]: m for m in probe["measurements"] if m["name"] == "phi1_edges"}
        self.assertEqual(edges["phi1_edges"]["limits"], {"min": mk.PROBE_REC, "max": mk.PROBE_REC})
        self.assertEqual(json.loads(json.dumps(mk.build_request())), self.pex)


if __name__ == "__main__":
    unittest.main()
