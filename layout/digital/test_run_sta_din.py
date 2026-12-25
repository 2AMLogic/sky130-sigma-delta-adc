"""Tests for the measured-minimum `din` STA evidence (DR-020; issue #562). Run:
python3 -I -m unittest discover -s layout/digital -p 'test_*.py'

No klt, no OpenROAD, no PDK: committed requests, reports and records, and
mutated copies of them.
"""
import json
import pathlib
import sys
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import run_sta_din as din  # noqa: E402

io = din.io
DR = din.rs.REPO / "spec/decisions/DR-020-din-min-delay-per-process.md"


def load(path):
    return json.loads(path.read_text())


def corners(paths):
    return {c["corner"]: c for p in paths for c in load(p)["corners"]}


class CommittedEvidence(unittest.TestCase):
    def setUp(self):
        self.new = corners(din.report_path(g) for g in din.GROUPS)

    def test_admits_and_is_not_stale(self):
        self.assertEqual(din.committed_problems(), [])

    def test_the_two_groups_are_the_ten_corners(self):
        self.assertEqual(sorted(self.new), sorted(load(io.REQUEST)["pdk"]["corners"]))

    def test_each_request_differs_only_in_corners_and_the_din_minimum(self):
        base = load(io.REQUEST)
        for group in din.GROUPS:
            request = load(din.request_path(group))
            request["pdk"]["corners"] = base["pdk"]["corners"]
            request["constraints"]["input_delays"]["din"]["min_ns"] = \
                base["constraints"]["input_delays"]["din"]["min_ns"]
            self.assertEqual(request, base)

    def test_every_boundary_path_is_met(self):
        for name, corner in self.new.items():
            for port in io.PORTS:
                for side in ("setup", "hold"):
                    self.assertGreaterEqual(corner["port_paths"][port][side]["slack_ns"], 0,
                                            f"{name} {port} {side}")
            self.assertEqual((corner["setup_violation_count"], corner["hold_violation_count"]),
                             (0, 0), name)

    def test_only_din_hold_moved_from_the_dr_019_report(self):
        for name, old in corners([io.REPORT]).items():
            for port in io.PORTS:
                for side in ("setup", "hold"):
                    if (port, side) != ("din", "hold"):
                        self.assertEqual(self.new[name]["port_paths"][port][side]["slack_ns"],
                                         old["port_paths"][port][side]["slack_ns"], f"{name} {port} {side}")

    def test_the_record_s_table(self):
        text = DR.read_text()
        old = corners([io.REPORT])
        for name, corner in self.new.items():
            paths = corner["port_paths"]
            cells = [old[name]["port_paths"]["din"]["hold"]["slack_ns"], paths["din"]["hold"]["slack_ns"],
                     paths["din"]["setup"]["slack_ns"], paths["rst"]["setup"]["slack_ns"],
                     paths["rst"]["hold"]["slack_ns"]]
            cells += [min(paths[p][s]["slack_ns"] for p in io.OUTPUTS) for s in ("setup", "hold")]
            self.assertIn(f"| `{name}` | " + " | ".join(f"{v:.3f}" for v in cells) + " |", text)
        for group in din.GROUPS:
            edge, record, corner = din.source_edge(group)
            self.assertIn(f"| `{group}` | {edge:.3f} | `{record}` `{corner}` | "
                          f"{din.din_min_ns(group):.1f} |", text)

    def test_no_uncertainty_or_derate_is_applied(self):
        for group in din.GROUPS:
            report = load(din.report_path(group))
            self.assertEqual((report["clock_uncertainty"]["applied"], report["timing_derate"]["applied"]),
                             (False, False), group)

    def test_the_tightest_hold_corner(self):
        slack, name = min((c["port_paths"]["din"]["hold"]["slack_ns"], n) for n, c in self.new.items())
        self.assertEqual((name, round(slack, 3)), ("ss_n40C_1v76", 0.022))
        self.assertIn(f"`{name}`, at {slack:.3f} ns", DR.read_text())

    def test_the_record_s_dp_dn_figures(self):
        """The loop bench's clk-to-dp/dn delays the record cites (a sibling of bs)."""
        record = load(din.rs.REPO / "sim/comparator-decision/record.json")
        seen = {}
        for name, x in record["variants"]["loop"]["corners"].items():
            seen[name] = [(abs(x[f"vod_{k}"]) * 1e3,
                           (x[f"tphi1_{k}"] + x[f"tdec_{k}"]) * 1e9
                           - (din.CLOCK_RISE_NS + k * din.PERIOD_NS))
                          for k in (int(key[5:]) for key in x if key.startswith("flip_"))
                          if x[f"flip_{k}"] == 1.0]
        text = DR.read_text()
        for name in ("ss/1.620V/125C", "ss/1.620V/-40C"):
            vod, delay = zip(*seen[name])
            self.assertIn(f"| `{name}` | {min(vod):.0f} to {max(vod):.0f} | "
                          f"{min(delay):.3f} to {max(delay):.3f} |", text)
        earliest = min(d for n, rows in seen.items() if n.startswith("ss/1.620V") for _, d in rows)
        self.assertIn(f"is {earliest:.3f} ns (27 °C)", text)
        self.assertIn(f"{min(d for _, d in seen['ss/1.800V/-40C']):.3f} ns. That is a sibling node",
                      " ".join(text.split()))

    def test_the_minima_and_their_sources(self):
        self.assertEqual({g: din.din_min_ns(g) for g in din.GROUPS}, {"ss1v60": 2.2, "rest": 1.0})
        self.assertEqual(din.source_edge("ss1v60")[2], "ss/vclk=1.620_vdda=1.620V/-40C")
        self.assertEqual(din.group_corners("ss1v60"), ["ss_100C_1v60", "ss_n40C_1v60"])

    def test_the_stand_in_map_still_reads_the_same(self):
        text = (din.rs.REPO / "layout/README.md").read_text()
        for corner, point in (("ss_100C_1v60", "ss / 125 C / 1.62 V"),
                              ("ss_n40C_1v60", "ss / -40 C / 1.62 V")):
            self.assertIn(f"| `{corner}` | {point} |", text)


class Gates(unittest.TestCase):
    def refused(self, change):
        report = load(din.report_path("ss1v60"))
        change(report)
        self.assertTrue(din.report_problems(report, "ss1v60"))

    def test_an_incomplete_corner(self):
        self.refused(lambda r: r["corners"][0]["constraint_completeness"].update(status="incomplete"))

    def test_a_missing_corner(self):
        self.refused(lambda r: r["corners"].pop())

    def test_an_untimed_input(self):
        self.refused(lambda r: r["corners"][0]["port_paths"].pop("din"))

    def test_another_def(self):
        self.refused(lambda r: r["provenance"]["input"].update(content_hash="sha256:" + "0" * 64))


if __name__ == "__main__":
    unittest.main()
