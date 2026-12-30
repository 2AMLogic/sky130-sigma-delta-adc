"""Tests for the simulated-minimum `din` STA evidence (DR-021; issue #562). Run:
python3 -I -m unittest discover -s layout/digital -p 'test_*.py'

No klt, no OpenROAD, no PDK: committed requests, reports and records, and
mutated copies of them.
"""
import io as streams
import json
import pathlib
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stderr, redirect_stdout
from threading import Event
from unittest.mock import patch

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import run_sta_din as din  # noqa: E402

io = din.io
DR = din.rs.REPO / "spec/decisions/DR-021-din-min-delay-per-process.md"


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

    def test_the_din_hold_gain_matches_the_request(self):
        old = corners([io.REPORT])
        baseline_min = load(io.REQUEST)["constraints"]["input_delays"]["din"]["min_ns"]
        for group in din.GROUPS:
            delta = din.din_min_ns(group) - baseline_min
            for name in din.group_corners(group):
                for port in io.PORTS:
                    for side in ("setup", "hold"):
                        with self.subTest(corner=name, port=port, side=side):
                            before = old[name]["port_paths"][port][side]["slack_ns"]
                            after = self.new[name]["port_paths"][port][side]["slack_ns"]
                            if (port, side) == ("din", "hold"):
                                self.assertAlmostEqual(after - before, delta, places=4)
                            else:
                                self.assertEqual(after, before)

    def test_the_record_s_table(self):
        text = DR.read_text()
        old = corners([io.REPORT])
        for name, corner in self.new.items():
            paths = corner["port_paths"]
            cells = [old[name]["port_paths"]["din"]["hold"]["slack_ns"], paths["din"]["hold"]["slack_ns"],
                     paths["din"]["setup"]["slack_ns"], paths["rst"]["setup"]["slack_ns"],
                     paths["rst"]["hold"]["slack_ns"]]
            cells += [min(paths[p][s]["slack_ns"] for p in io.OUTPUTS) for s in ("setup", "hold")]
            values = [f"{v:.3f}" for v in cells]
            if name in din.SS_1V60:
                values[1] += " (provisional)"
            self.assertIn(f"| `{name}` | " + " | ".join(values) + " |", text)
        for group in din.GROUPS:
            edge, record, corner = din.source_edge(group)
            status = " (provisional)" if group == "ss1v60" else ""
            self.assertIn(f"| `{group}` | {edge:.3f} | `{record}` `{corner}` | "
                          f"{din.din_min_ns(group):.1f}{status} |", text)

    def test_no_uncertainty_or_derate_is_applied(self):
        for group in din.GROUPS:
            report = load(din.report_path(group))
            self.assertEqual((report["clock_uncertainty"]["applied"], report["timing_derate"]["applied"]),
                             (False, False), group)

    def test_the_tightest_hold_corner(self):
        slack, name = min((c["port_paths"]["din"]["hold"]["slack_ns"], n) for n, c in self.new.items())
        self.assertEqual((name, round(slack, 3)), ("ss_n40C_1v76", 0.036))
        self.assertEqual((slack, name),
                         min((c["worst_hold_slack_ns"], n) for n, c in self.new.items()))
        self.assertIn(f"`{name}`, at {slack:.3f} ns", DR.read_text())
        layout_readme = (din.rs.REPO / "layout/README.md").read_text()
        self.assertIn(f"{slack:.3f} ns at `{name}`", layout_readme)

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

    def test_only_the_dr_008_stand_ins_supply_the_ss1v60_minimum(self):
        slow_edge = din.source_edge("ss1v60")
        record = load(din.RECORDS[0])
        other_ss_corner = "ss/vclk=1.760_vdda=1.760V/-40C"
        record["corners"][other_ss_corner] = {
            "bs_edge_times_s": [11e-9], "bs_edges": 1, "bs_edges_truncated": False,
        }
        with tempfile.TemporaryDirectory() as directory:
            extra = pathlib.Path(directory) / din.RECORDS[0].name
            extra.write_text(json.dumps(record))
            with patch.object(din, "RECORDS", (extra, din.RECORDS[1])):
                self.assertEqual(din.source_edge("ss1v60"), slow_edge)
                self.assertEqual(din.source_edge("rest")[2], other_ss_corner)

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


class SourceCoverage(unittest.TestCase):
    def setUp(self):
        self.directory = pathlib.Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.records = tuple(self.directory / p.name for p in din.RECORDS)
        self.originals = din.RECORDS
        self.enterContext(patch.object(din, "RECORDS", self.records))
        self.enterContext(patch.object(din, "BINDING", self.directory / din.BINDING.name))

    def test_empty_slow_corner_is_refused_even_after_rebinding(self):
        for name in sorted(din.SS_1V60_SOURCES):
            with self.subTest(corner=name):
                for original, copy in zip(self.originals, self.records):
                    record = load(original)
                    record["corners"][name]["bs_edge_times_s"] = []
                    copy.write_text(json.dumps(record))
                din.BINDING.write_text(json.dumps(din.binding()))
                self.assertIn(name, "\n".join(din.committed_problems()))
                with self.assertRaisesRegex(ValueError, name):
                    din.request("ss1v60")

    def test_each_record_must_cover_both_slow_points(self):
        name = "ss/vclk=1.620_vdda=1.620V/125C"
        record = load(self.originals[0])
        del record["corners"][name]
        self.records[0].write_text(json.dumps(record))
        self.records[1].write_bytes(self.originals[1].read_bytes())
        with self.assertRaisesRegex(ValueError, name):
            din.din_min_ns("ss1v60")

    def test_every_declared_anchor_must_be_present(self):
        name = "ff/vclk=1.980_vdda=1.980V/-40C"
        for original, copy in zip(self.originals, self.records):
            record = load(original)
            del record["corners"][name]
            copy.write_text(json.dumps(record))
        din.BINDING.write_text(json.dumps(din.binding()))
        self.assertIn(name, "\n".join(din.committed_problems()))
        for group in din.GROUPS:
            with self.assertRaisesRegex(ValueError, name):
                din.request(group)

    def test_a_narrowed_anchor_declaration_is_refused(self):
        record = load(self.originals[0])
        record["corner_set"]["anchors"].pop(3)
        del record["corners"]["ff/vclk=1.980_vdda=1.980V/-40C"]
        self.records[0].write_text(json.dumps(record))
        self.records[1].write_bytes(self.originals[1].read_bytes())
        with self.assertRaisesRegex(ValueError, "declared anchors"):
            din.din_min_ns("rest")

    def test_incomplete_crossings_cannot_supply_a_minimum(self):
        self.records[0].write_bytes(self.originals[0].read_bytes())
        for group, name in (("ss1v60", "ss/vclk=1.620_vdda=1.620V/-40C"),
                            ("rest", "ff/vclk=1.980_vdda=1.980V/-40C")):
            for field, value in (("bs_edges", 1), ("bs_edges_truncated", True),
                                 ("bs_edges_truncated", None)):
                with self.subTest(corner=name, field=field):
                    record = load(self.originals[1])
                    record["corners"][name][field] = value
                    self.records[1].write_text(json.dumps(record))
                    with self.assertRaisesRegex(ValueError, name):
                        din.din_min_ns(group)


class Regeneration(unittest.TestCase):
    def setUp(self):
        self.directory = pathlib.Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.reports = {g: din.report_path(g).read_text() for g in din.GROUPS}
        self.enterContext(patch.object(din, "HERE", self.directory))
        self.enterContext(patch.object(din, "BINDING", self.directory / din.BINDING.name))
        self.enterContext(patch.object(din.rs, "pdk_root", return_value="pdk"))
        self.run_klt = self.enterContext(patch.object(din.rs, "run_klt", side_effect=self.replay))
        self.errors = self.enterContext(redirect_stderr(streams.StringIO()))
        self.enterContext(redirect_stdout(streams.StringIO()))

    def replay(self, klt, args, *, cwd):
        request = pathlib.Path(args[1])
        self.assertEqual(request.parent.parent, self.directory)
        self.assertEqual(cwd, din.rs.REPO)
        for group in din.GROUPS:
            self.assertFalse(din.request_path(group).exists())
            self.assertFalse(din.report_path(group).exists())
        self.assertFalse(din.BINDING.exists())
        group = "ss1v60" if load(request)["pdk"]["corners"] == list(din.SS_1V60) else "rest"
        return 0, self.reports[group], ""

    def test_invalid_source_refuses_before_sta(self):
        name = "ss/vclk=1.620_vdda=1.620V/-40C"
        record = load(din.RECORDS[0])
        record["corners"][name]["bs_edge_times_s"] = []
        copy = self.directory / din.RECORDS[0].name
        copy.write_text(json.dumps(record))
        with patch.object(din, "RECORDS", (copy, din.RECORDS[1])):
            self.assertEqual(din.regenerate(["klt"]), 1)
        self.assertIn(name, self.errors.getvalue())
        self.run_klt.assert_not_called()

    def test_failure_at_either_group_allows_immediate_retry(self):
        slow = self.reports["ss1v60"]
        for results in ([(1, "", "engine failed")], [(1, slow, "engine failed")],
                        [(0, slow, ""), (0, slow, "")]):
            self.run_klt.side_effect = results
            self.assertEqual(din.regenerate(["klt"]), 1)
            self.assertEqual(list(self.directory.iterdir()), [])
        self.run_klt.side_effect = self.replay
        self.assertEqual(din.regenerate(["klt"]), 0)
        self.assertEqual(din.committed_problems(), [])

    def test_late_binding_collision_rolls_back_only_our_files(self):
        def collide(*args, **kwargs):
            result = self.replay(*args, **kwargs)
            if self.run_klt.call_count == 2:
                din.BINDING.write_text("another writer's evidence")
            return result

        self.run_klt.side_effect = collide
        self.assertEqual(din.regenerate(["klt"]), 1)
        self.assertEqual(list(self.directory.iterdir()), [din.BINDING])
        self.assertEqual(din.BINDING.read_text(), "another writer's evidence")

    def test_competing_writer_preserves_the_first_run(self):
        started, resume = Event(), Event()

        def pause(*args, **kwargs):
            started.set()
            self.assertTrue(resume.wait(5))
            return self.replay(*args, **kwargs)

        self.run_klt.side_effect = pause
        with ThreadPoolExecutor(max_workers=1) as pool:
            first = pool.submit(din.regenerate, ["klt"])
            try:
                self.assertTrue(started.wait(5))
                self.assertEqual(din.regenerate(["klt"]), 1)
                self.assertIn("another writer", self.errors.getvalue())
            finally:
                resume.set()
            self.assertEqual(first.result(), 0)
        self.assertEqual(self.run_klt.call_count, 2)
        self.assertEqual(din.committed_problems(), [])
        published = {p.name: p.read_bytes() for p in self.directory.iterdir()}
        self.assertEqual(len(published), 5)
        self.assertEqual(din.regenerate(["klt"]), 1)
        self.assertEqual({p.name: p.read_bytes() for p in self.directory.iterdir()}, published)


class OverlappingEntryPoints(unittest.TestCase):
    """`run_sta_io.py` and this runner at once, over a klt that shares scratch per request directory."""

    def setUp(self):
        self.directory = pathlib.Path(self.enterContext(tempfile.TemporaryDirectory()))
        for name in ("REQUEST", "CONTROL_REQUEST"):
            copy = self.directory / getattr(io, name).name
            copy.write_bytes(getattr(io, name).read_bytes())
            self.enterContext(patch.object(io, name, copy))
        self.reports = {io.REQUEST.name: io.REPORT.read_text(),
                        io.CONTROL_REQUEST.name: io.CONTROL_REPORT.read_text()}
        self.reports.update({din.request_path(g).name: din.report_path(g).read_text()
                             for g in din.GROUPS})
        for name in ("REPORT", "CONTROL_REPORT", "BINDING"):
            self.enterContext(patch.object(io, name, self.directory / getattr(io, name).name))
        self.enterContext(patch.object(io, "BOUND", (io.REQUEST, io.CONTROL_REQUEST,
                                                    io.REPORT, io.CONTROL_REPORT)))
        self.enterContext(patch.object(din, "HERE", self.directory))
        self.enterContext(patch.object(din, "BINDING", self.directory / din.BINDING.name))
        self.enterContext(patch.object(din.rs, "pdk_root", return_value="pdk"))
        self.enterContext(patch.object(din.rs, "run_klt", side_effect=self.engine))
        self.enterContext(redirect_stdout(streams.StringIO()))
        self.written, self.resume = Event(), Event()
        self.timed = {}

    def engine(self, klt, args, *, cwd):
        request = pathlib.Path(args[1])
        script = request.parent / ".klt" / "sta" / "decimator_ss_100C_1v60.tcl"
        script.parent.mkdir(parents=True, exist_ok=True)
        script.write_text(str(load(request)["constraints"]["input_delays"]["din"]["min_ns"]))
        if request == io.REQUEST:
            self.written.set()
            self.assertTrue(self.resume.wait(5))
        self.timed[request.name] = float(script.read_text())
        return 0, self.reports[request.name], ""

    def test_each_reproduces_its_serial_result(self):
        with ThreadPoolExecutor(max_workers=1) as pool:
            historical = pool.submit(io.regenerate, ["klt"])
            try:
                self.assertTrue(self.written.wait(5))
                self.assertEqual(din.regenerate(["klt"]), 0)
            finally:
                self.resume.set()
            self.assertEqual(historical.result(), 0)
        self.assertEqual(self.timed[io.REQUEST.name], 1.0)
        self.assertEqual(self.timed[din.request_path("ss1v60").name], 2.2)
        self.assertEqual(self.timed[din.request_path("rest").name], 1.0)


if __name__ == "__main__":
    unittest.main()
