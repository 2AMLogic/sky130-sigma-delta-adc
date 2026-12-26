"""Tests for the block-boundary I/O STA's evidence (DR-019; issue #560). Run:
python3 -I -m unittest discover -s layout/digital -p 'test_*.py'

No klt, no OpenROAD, no PDK: committed requests, reports and simulation
records, and mutated copies of them. A stale report fails here through the
binding's sha256s and the report's DEF and SPEF hashes.
"""
import json
import pathlib
import sys
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import run_sta_io as io  # noqa: E402

REPO = io.rs.REPO
DR = REPO / "spec/decisions/DR-019-decimator-boundary-io-budget.md"
PERIOD_NS = 195.3125
CLOCK_RISE_NS = 10.1
HALF_NS = PERIOD_NS / 2


def load(path):
    return json.loads(path.read_text())


class CommittedEvidence(unittest.TestCase):
    def test_admits_and_is_not_stale(self):
        self.assertEqual(io.committed_problems(), [])

    def test_the_request_is_the_spef_request_plus_the_budget(self):
        request = load(io.REQUEST)
        constraints = request["constraints"]
        added = {k: constraints.pop(k) for k in
                 ("input_delays", "output_delays", "output_load_pf", "report_ports")}
        self.assertEqual(request, load(io.rs.STA_REQUEST))
        self.assertEqual(added["input_delays"], {"din": {"min_ns": 1.0, "max_ns": 10.0},
                                                 "rst": {"min_ns": 2.0, "max_ns": HALF_NS}})
        self.assertEqual(added["output_delays"],
                         {p: {"min_ns": 0.0, "max_ns": HALF_NS} for p in io.OUTPUTS})
        self.assertEqual(added["output_load_pf"], 0.05)
        self.assertEqual(added["report_ports"], io.PORTS)

    def test_the_control_differs_only_in_an_output_delay_beyond_the_period(self):
        request, control = load(io.REQUEST), load(io.CONTROL_REQUEST)
        for delay in control["constraints"]["output_delays"].values():
            self.assertGreater(delay["max_ns"], PERIOD_NS)
            delay["max_ns"] = HALF_NS
        self.assertEqual(control, request)

    def test_only_din_hold_at_the_two_slow_corners_is_negative(self):
        negative = {(c["corner"], port, side)
                    for c in load(io.REPORT)["corners"]
                    for port, paths in c["port_paths"].items()
                    for side in ("setup", "hold") if paths[side]["slack_ns"] < 0}
        self.assertEqual(negative, {("ss_100C_1v60", "din", "hold"), ("ss_n40C_1v60", "din", "hold")})


class Gates(unittest.TestCase):
    def setUp(self):
        self.report = load(io.REPORT)

    def refused(self):
        self.assertTrue(io.report_problems(self.report))

    def test_an_incomplete_corner(self):
        self.report["corners"][0]["constraint_completeness"]["status"] = "incomplete"
        self.refused()

    def test_an_untimed_input(self):
        self.report["corners"][1]["port_paths"]["din"]["hold"] = {"status": "no_paths", "slack_ns": None}
        self.refused()

    def test_a_missing_port(self):
        del self.report["corners"][2]["port_paths"]["rst"]
        self.refused()

    def test_a_reordered_corner_set(self):
        self.report["corners"].reverse()
        self.assertEqual(
            io.report_problems(self.report),
            ["the corners are not the declared ten, in order"],
        )

    def test_another_def(self):
        self.report["provenance"]["input"]["content_hash"] = "sha256:" + "0" * 64
        self.refused()

    def test_another_spef(self):
        self.report["spef_content_hash"] = "sha256:" + "0" * 64
        self.refused()

    def test_a_control_without_violations(self):
        self.assertTrue(io.control_problems(self.report))


class Sources(unittest.TestCase):
    """DR-019's derived numbers against the simulation records it links."""

    def test_the_din_max_source(self):
        corners = load(REPO / "sim/comparator-decision/record.json")["variants"]["loop"]["corners"]
        self.assertEqual(len(corners), 45)
        latest, name = max(
            ((c[f"tphi1_{k}"] + c[f"tdec_{k}"]) * 1e9 - (CLOCK_RISE_NS + k * PERIOD_NS), name)
            for name, c in corners.items() for k in range(4, 14) if c[f"flip_{k}"])
        self.assertEqual((f"{latest:.3f}", name), ("6.599", "sf/1.620V/-40C"))
        self.assertLess(latest, load(io.REQUEST)["constraints"]["input_delays"]["din"]["max_ns"])

    def test_the_bitstream_edge_sources(self):
        edges = [((t * 1e9) % PERIOD_NS - CLOCK_RISE_NS, name)
                 for record in ("record.json", "record-long.json")
                 for name, c in load(REPO / "sim/modulator-tran" / record)["corners"].items()
                 for t in c["bs_edge_times_s"]]
        self.assertEqual(f"{min(edges)[0]:.3f}", "1.007")
        self.assertEqual(f"{max(edges)[0]:.3f}", "4.464")
        self.assertEqual(f"{min(e for e, n in edges if n.startswith('ss/')):.2f}", "2.30")

    def test_the_record_s_table_and_hold_threshold(self):
        text = DR.read_text()
        for corner in load(io.REPORT)["corners"]:
            paths = corner["port_paths"]
            cells = [paths[p][s]["slack_ns"] for p in ("din", "rst") for s in ("setup", "hold")]
            cells += [min(paths[p][s]["slack_ns"] for p in io.OUTPUTS) for s in ("setup", "hold")]
            row = f"| `{corner['corner']}` | " + " | ".join(f"{v:.3f}" for v in cells) + " |"
            self.assertIn(row, text)
            if corner["corner"] == "ss_n40C_1v60":
                self.assertIn(f"{1.0 - paths['din']['hold']['slack_ns']:.3f} ns after `clk`", text)


if __name__ == "__main__":
    unittest.main()
