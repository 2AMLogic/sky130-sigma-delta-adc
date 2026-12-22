"""sim/modulator-pex/run_pex.py: the admission gates, read against the committed record.

`report.json`, `modulator.pex.spice` and its device-only twin are fleet
output; these tests only read them. No EDA tools.
"""
import contextlib
import copy
import io
import json
import pathlib
import re
import shutil
import sys
import tempfile
import unittest
from unittest import mock

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import make_request as mk  # noqa: E402
import run_pex as rp  # noqa: E402

REPORT_PATH = HERE / "report.json"
REPORT = json.loads(REPORT_PATH.read_text()) if REPORT_PATH.exists() else None
ANCHORS = set(mk.tran.ANCHOR_POINTS)
BASELINE_LEAD = "- **The schematic leg is the #33 baseline in its statistics"


def baseline_block():
    """The README's schematic-leg-vs-baseline bullet: its lead line up to the
    next line that is not indented under it."""
    lines = (HERE / "README.md").read_text().splitlines()
    starts = [i for i, line in enumerate(lines) if line.startswith(BASELINE_LEAD)]
    if len(starts) != 1:
        raise AssertionError(f"README.md has {len(starts)} bullets starting {BASELINE_LEAD!r}; expected 1")
    start = starts[0]
    end = next((i for i in range(start + 1, len(lines))
                if lines[i].strip() and not lines[i].startswith(" ")), len(lines))
    return "\n".join(lines[start:end])


def quoted(max_rel: float, text: str) -> str:
    """A `baseline_differences` max_rel in percent, at the precision `text` uses."""
    return f"{max_rel * 100:.{len(text.partition('.')[2])}f}"


@unittest.skipUnless(REPORT, "report.json is not committed")
class CommittedReport(unittest.TestCase):
    def test_passes_every_admission_gate(self):
        self.assertEqual(rp.report_problems(REPORT, pin=rp.KLT_PIN), [])

    def test_check_exit_code_is_zero(self):
        self.assertEqual(rp.main(["--check"]), 0)

    def test_status_follows_the_spec_rows_not_the_run(self):
        """The run completed; a row that misses its limit is the result."""
        self.assertIn(REPORT["status"], ("pass", "fail"))
        self.assertEqual(REPORT["errored"], 0)
        self.assertEqual(REPORT["corner_count"], len(ANCHORS))
        self.assertEqual(len(REPORT["delta"]), len(ANCHORS) * len(rp.KEYS))

    def test_body_bias_is_stated(self):
        self.assertEqual(REPORT["body_bias"]["status"], "biased")
        self.assertEqual(REPORT["body_bias"]["unbiased_device_count"], 0)

    def test_the_limit_bearing_rows_keep_their_verdicts_on_every_leg(self):
        rows = {}
        for row in REPORT["delta"]:
            rows.setdefault(row["measurement"], set()).add(
                (row["schematic_status"], row["extracted_status"], row["device_only_status"]))
        for name in ("p_ana", "phi1_edges", "bs_edges"):
            self.assertEqual(rows[name], {("pass", "pass", "pass")}, name)
        for name in ("o1_swing_pp", "o2_swing_pp"):
            self.assertEqual(rows[name], {("fail", "fail", "fail")}, name)


class ScalarRows(unittest.TestCase):
    def test_keys_are_this_request_s_card_names_in_order(self):
        # Derived from the post-layout request's own cards, never hand-listed
        # (issue #550), so a card the generator adds is admitted by name here
        # without a second edit.
        request = json.loads((HERE / mk.REQUEST).read_text())
        self.assertEqual(rp.KEYS, tuple(m["name"] for m in request["measurements"]))
        self.assertEqual(rp.KEYS, tuple(m["name"] for m in mk.measurements()))
        self.assertEqual(len(rp.KEYS), 22)
        self.assertEqual(len(set(rp.KEYS)), 22)

    def test_keys_are_the_transient_bench_s_scalar_names(self):
        # The port rewriting moves no name: the post-layout comparison reads
        # the same rows the transient runner carries into its summary.
        self.assertEqual(rp.KEYS, mk.tran.KEYS)


class CornerId(unittest.TestCase):
    def test_the_anchor_ids_name_the_dr002_anchor_set(self):
        ids = ["tt/vclk=1.800_vdda=1.800V/27C", "ss/vclk=1.620_vdda=1.620V/125C",
               "ss/vclk=1.620_vdda=1.620V/-40C", "ff/vclk=1.980_vdda=1.980V/-40C",
               "ff/vclk=1.980_vdda=1.980V/125C", "sf/vclk=1.800_vdda=1.800V/27C",
               "fs/vclk=1.800_vdda=1.800V/27C"]
        self.assertEqual({rp.corner_anchor(c) for c in ids}, ANCHORS)

    def test_anything_else_is_not_an_anchor(self):
        for bad in ("tt/27C", "", "tt/vclk=1.800_vdda=1.800V", "tt/vdda=1.800V/hot"):
            self.assertIsNone(rp.corner_anchor(bad), bad)


class NetlistReaders(unittest.TestCase):
    parasitic = (HERE / "modulator.pex.spice").read_text() if (HERE / "modulator.pex.spice").exists() else ""
    device_only = (HERE / "modulator.pex.device-only.spice").read_text() if (HERE / "modulator.pex.device-only.spice").exists() else ""

    def test_fold_joins_continuations_and_drops_comments(self):
        text = "* c\nX1 a b\n+ c d m W=1\n\n*.not a card\nR1 a b 2\n.SUBCKT t a\n+ b\n.ENDS t\n"
        self.assertEqual(rp.fold(text), ["X1 a b c d m W=1", "R1 a b 2",
                                         ".SUBCKT t a b", ".ENDS t"])

    def test_header_is_read_in_declared_order(self):
        text = ".SUBCKT top b\n+ a c\nX1 a b c m\n.ENDS top\n"
        self.assertEqual(rp.subckt_header(text, "top"), ["b", "a", "c"])
        self.assertIsNone(rp.subckt_header(text, "other"))

    @unittest.skipUnless(parasitic and device_only, "the extracted netlists are not committed")
    def test_both_extracted_headers_are_the_pin_list_the_deck_binds(self):
        for text in (self.parasitic, self.device_only):
            self.assertEqual(rp.subckt_header(text, mk.TOP), mk.extracted_header())

    @unittest.skipUnless(parasitic and device_only, "the extracted netlists are not committed")
    def test_device_only_is_the_parasitic_netlist_without_its_rc(self):
        self.assertTrue(rp.device_cards_agree(self.parasitic, self.device_only))
        self.assertEqual(len(rp.device_cards(self.parasitic)), 396)
        self.assertEqual(len(rp.device_cards(self.device_only)), 396)
        self.assertTrue(any("__t" in tok for card in rp.device_cards(self.parasitic) for tok in card))
        self.assertFalse(any("__t" in tok for card in rp.device_cards(self.device_only) for tok in card))

    @unittest.skipUnless(parasitic and device_only, "the extracted netlists are not committed")
    def test_a_changed_device_card_is_caught(self):
        changed = self.device_only.replace("L=0.15 W=4 AS=1.88", "L=0.15 W=4 AS=1.89", 1)
        self.assertNotEqual(changed, self.device_only)
        self.assertFalse(rp.device_cards_agree(self.parasitic, changed))
        starless = "\n".join(line for line in self.parasitic.splitlines()
                            if not line.startswith("R") and not line.startswith("+"))
        self.assertFalse(rp.device_cards_agree(starless, self.device_only))


@unittest.skipUnless(REPORT, "report.json is not committed")
class GatesRefuse(unittest.TestCase):
    """Every gate, fed the committed report with one thing broken."""

    def problems(self, report=None, **paths):
        return rp.report_problems(report if report is not None else copy.deepcopy(REPORT),
                                  **{"pin": rp.KLT_PIN, **paths})

    def test_a_clean_copy_is_admitted(self):
        self.assertEqual(self.problems(), [])

    def test_status_and_execution(self):
        for field, value in (("status", "error"), ("status", "not_checked"), ("errored", 1),
                             ("unfinished", [{}]), ("backend_failure", {"code": "batch_no_capacity"}),
                             ("pin_count_mismatch", {"detail": "x"}),
                             ("pin_order_mismatch", {"detail": "x"}),
                             ("flat_dut_mismatch", {"detail": "x"}),
                             ("flatten_schematic", True),
                             ("measurement", {"mode": "command"})):
            report = copy.deepcopy(REPORT)
            report[field] = value
            with self.subTest(field=field, value=value):
                self.assertTrue(self.problems(report))

    def test_the_layout_it_extracted(self):
        for field, value in (("layout", {"path": "layout/analog/other.gds", "scope": "repo"}),
                             ("provenance", {**REPORT["provenance"],
                                             "input": {"content_hash": "sha256:" + "0" * 64, "role": "layout"}}),
                             ("provenance", {**REPORT["provenance"], "klt_version": "0.0.1"})):
            report = copy.deepcopy(REPORT)
            report[field] = value
            with self.subTest(field=field):
                self.assertTrue(self.problems(report))
        self.assertTrue(self.problems(pin="0.0.1"))

    def test_the_inputs_it_ran(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = pathlib.Path(tmp)
            for source, kwargs in ((HERE / mk.REQUEST, {"request": tmp / "request.json"}),
                                   (HERE / mk.REFERENCE, {"reference": tmp / "pex_reference.spice"}),
                                   (HERE / mk.DECK, {"deck": tmp / "modulator_pex.cir"})):
                (tmp / source.name).write_bytes(source.read_bytes() + b"\n")
                with self.subTest(source.name):
                    self.assertTrue(self.problems(**kwargs))
                (tmp / source.name).unlink()
                with self.subTest(source.name + " missing"):
                    self.assertTrue(self.problems(**kwargs))

    def test_the_positional_contract(self):
        with tempfile.TemporaryDirectory() as tmp:
            moved = pathlib.Path(tmp) / "moved.spice"
            head = mk.extracted_header()
            lines = (HERE / "modulator.pex.spice").read_text().splitlines(keepends=True)
            first = next(i for i, line in enumerate(lines) if line.startswith(".SUBCKT "))
            # the header is written on two physical lines; fold them, then rotate
            while lines[first + 1].startswith("+"):
                lines[first] = lines[first].rstrip("\n") + " " + lines[first + 1][1:].lstrip()
                del lines[first + 1]
            self.assertEqual(lines[first].split()[2:], head)
            lines[first] = ".SUBCKT " + " ".join([mk.TOP] + head[1:] + head[:1]) + "\n"
            moved.write_text("".join(lines))
            self.assertEqual(rp.subckt_header(moved.read_text(), mk.TOP), head[1:] + head[:1])
            self.assertIn("extracted .SUBCKT", " ".join(self.problems(netlist=moved)))

    def test_coverage(self):
        kept = REPORT["delta"][0]["corner_id"]
        one_corner = [r for r in REPORT["delta"] if r["corner_id"] != kept]
        self.assertTrue(self.problems({**REPORT, "delta": one_corner}))
        renamed = copy.deepcopy(REPORT)
        renamed["delta"][3]["measurement"] = "o3_swing_pp"
        self.assertTrue(self.problems(renamed))
        legless = copy.deepcopy(REPORT)
        legless["delta"][5]["device_only_value"] = None
        self.assertTrue(self.problems(legless))
        self.assertTrue(self.problems({**REPORT, "device_only_netlist": None}))

    def test_extraction_matches_the_item_2_and_4_evidence(self):
        for key in ("device_count", "net_count"):
            report = copy.deepcopy(REPORT)
            report["extraction"][key] += 1
            with self.subTest(key):
                self.assertTrue(self.problems(report))
        biased = copy.deepcopy(REPORT)
        biased["body_bias"]["status"] = "unbiased"
        self.assertTrue(self.problems(biased))
        with tempfile.TemporaryDirectory() as tmp:
            ev = pathlib.Path(tmp) / "ev.json"
            evidence = json.loads(rp.EXTRACT_EVIDENCE.read_text())
            evidence["raw_counts"][next(iter(evidence["raw_counts"]))] += 1
            ev.write_text(json.dumps(evidence))
            self.assertTrue(self.problems(evidence=ev))

    def test_a_tampered_device_only_netlist(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "modulator.pex.device-only.spice"
            text = (HERE / "modulator.pex.device-only.spice").read_text()
            path.write_text(text.replace("L=0.15 W=4 AS=1.88", "L=0.15 W=4 AS=1.89", 1))
            self.assertTrue(self.problems(device_only=path))


class Command(unittest.TestCase):
    def test_batch_flags(self):
        cmd = rp.pex_command(["klt"], pathlib.Path("request.json"), pathlib.Path("/pdk"),
                             mode=[], outdir=pathlib.Path("/o"), netlist_out=pathlib.Path("/n.spice"),
                             envelope_out=pathlib.Path("/e.json"))
        for flag in ("--deck", "sky130", "--pdk", "sky130A", "--top", mk.TOP, "--pins", mk.DECLARED_PINS,
                     "--device-only-leg", "--backend", "batch", "--wait-for-capacity", "600",
                     "--max-units-per-job", "1", "--max-concurrent-jobs", "3", "--format", "json"):
            self.assertIn(flag, cmd)
        self.assertNotIn("--resume", cmd)
        self.assertEqual(cmd[0], "klt")

    def test_resume_and_probe_modes(self):
        kw = dict(outdir=pathlib.Path("/o"), netlist_out=pathlib.Path("/n.spice"),
                  envelope_out=pathlib.Path("/e.json"))
        cmd = rp.pex_command(["klt"], pathlib.Path("r.json"), pathlib.Path("/pdk"), mode=["--resume"], **kw)
        self.assertEqual(cmd.count("--resume"), 1)
        local = rp.pex_command(["klt"], pathlib.Path("r.json"), pathlib.Path("/pdk"), mode=[], local=True, **kw)
        self.assertIn("--backend", local)
        self.assertIn("local", local)
        self.assertFalse(any(f.startswith("--wait") for f in local))

    @unittest.skipUnless(REPORT, "report.json is not committed")
    def test_summary_reads_the_committed_record(self):
        summary = rp.summarise(REPORT)
        self.assertEqual(list(summary), list(rp.KEYS))
        for name, s in summary.items():
            self.assertEqual(sum(s["extracted"].values()), len(ANCHORS), name)
            self.assertIn(rp.corner_anchor(s["worst_delta_pct"]["corner"]), ANCHORS)
        self.assertEqual(len(rp.baseline_differences(REPORT)), len(rp.KEYS))


@unittest.skipUnless(REPORT, "report.json is not committed")
class RecordNameRefusal(unittest.TestCase):
    """An existing report is refused whatever `--record-name` names (issue #515)."""

    FIRST = '{"status": "pass", "note": "the first record"}\n'
    REFUSED = "exists; evidence records are append-only (use --record-name)"

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.here = pathlib.Path(tmp.name)
        scratch = self.here / ".pex"
        scratch.mkdir()
        shutil.copyfile(REPORT_PATH, scratch / "report.json")
        for patched in (mock.patch.object(rp, "HERE", self.here),
                        mock.patch.object(rp, "SCRATCH", scratch)):
            patched.start()
            self.addCleanup(patched.stop)

    def run_main(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = rp.main(list(argv))
        return rc, out.getvalue(), err.getvalue()

    def test_a_name_that_does_not_exist_yet_is_written(self):
        rc, out, _ = self.run_main("--collect", "--record-name", "report-v2.json")
        self.assertEqual(rc, 0)
        self.assertIn("wrote report-v2.json", out)
        self.assertEqual((self.here / "report-v2.json").read_bytes(), REPORT_PATH.read_bytes())
        self.assertFalse((self.here / "report-v2.json.tmp").exists())

    def test_a_second_run_under_the_same_name_is_refused_and_leaves_the_first(self):
        (self.here / "report-v2.json").write_text(self.FIRST)
        rc, out, err = self.run_main("--collect", "--record-name", "report-v2.json")
        self.assertEqual(rc, 1)
        self.assertIn("REFUSE: report-v2.json " + self.REFUSED, err)
        self.assertEqual((self.here / "report-v2.json").read_text(), self.FIRST)
        self.assertNotIn("wrote", out)

    def test_the_default_name_is_refused_too(self):
        (self.here / "report.json").write_text(self.FIRST)
        rc, out, err = self.run_main("--collect")
        self.assertEqual(rc, 1)
        self.assertIn("REFUSE: report.json " + self.REFUSED, err)
        self.assertEqual((self.here / "report.json").read_text(), self.FIRST)
        self.assertNotIn("wrote", out)

    def test_the_fleet_run_is_refused_before_it_is_launched(self):
        (self.here / "report-v2.json").write_text(self.FIRST)
        with mock.patch.object(rp, "resolve_tools", return_value=(["klt"], self.here)) as resolve, \
                mock.patch.object(rp, "run_fleet") as fleet:
            rc, _, err = self.run_main("--record-name", "report-v2.json")
        self.assertEqual(rc, 1)
        self.assertIn("REFUSE: report-v2.json " + self.REFUSED, err)
        resolve.assert_not_called()
        fleet.assert_not_called()

    def test_the_probe_is_not_held_by_an_existing_report(self):
        shutil.copyfile(REPORT_PATH, self.here / "report.json")
        with mock.patch.object(rp, "resolve_tools", return_value=(["klt"], self.here)), \
                mock.patch.object(rp, "run_probe", return_value=0) as probe:
            rc, _, err = self.run_main("--probe")
        self.assertEqual((rc, err), (0, ""))
        probe.assert_called_once()


@unittest.skipUnless(REPORT, "report.json is not committed")
class BaselineProse(unittest.TestCase):
    """The README's schematic-leg-vs-baseline bullet, read against the record.

    The bullet claims the #33 baseline on the graded rows and accounts for
    every other row by name (issue #515), so it cannot read as a whole-leg
    claim again. `report.json` is append-only, so a figure here can only
    move by replacing that file; that must move the bullet and these pins
    together.
    """

    TABLE_ROW = re.compile(r"^\s*\|((?:\s*`[a-z0-9_]+`,?)+)\s*\|[^|]*\|\s*(\d+(?:\.\d+)?)\s*%"
                           r"(?: \(`([a-z0-9_]+)`\))?", re.M)
    GRADED = ("p_ana", "o1_swing_pp", "o2_swing_pp", "bs_edges", "phi1_edges")

    def setUp(self):
        self.diffs = rp.baseline_differences(REPORT)
        self.block = baseline_block()

    def test_the_lead_sentence_names_its_scope(self):
        lead = " ".join(self.block.split("**")[1].split())
        self.assertTrue(lead.startswith("The schematic leg is the #33 baseline in its statistics on the "
                                        "graded rows"), lead)

    def test_the_graded_rows_are_inside_the_ranges_the_bullet_quotes(self):
        for name, top in (("p_ana", "1.2"), ("o2_swing_pp", "6.6"), ("bs_edges", "3.0")):
            with self.subTest(name):
                self.assertEqual(quoted(self.diffs[name]["max_rel"], top), top)
        self.assertEqual(self.diffs["phi1_edges"]["max_rel"], 0.0)

    def test_the_bullet_says_how_many_rows_sit_outside_those_ranges(self):
        outside = {n for n, d in self.diffs.items() if round(d["max_rel"] * 100, 1) > 6.6}
        self.assertEqual(len(outside), 12)
        self.assertEqual(outside & set(self.GRADED), set())
        self.assertIn("12 of the 22 rows", self.block)

    def test_the_row_by_row_table_is_the_record(self):
        seen = []
        for names, top, at in self.TABLE_ROW.findall(self.block):
            names = re.findall(r"`([a-z0-9_]+)`", names)
            seen += names
            value = max(self.diffs[n]["max_rel"] for n in names)
            self.assertEqual(quoted(value, top), top, names)
            if at:
                self.assertEqual(max(names, key=lambda n: self.diffs[n]["max_rel"]), at, names)
        self.assertEqual(sorted(seen), sorted(rp.KEYS))

    def test_the_headline_the_tool_prints_is_the_figure_the_bullet_quotes(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rp.print_summary(REPORT)
        headline = next(line for line in out.getvalue().splitlines()
                        if "largest relative difference" in line)
        figure = re.search(r"largest relative difference \S+", headline).group()
        self.assertIn(figure, " ".join(self.block.split()))
        worst = max(self.diffs, key=lambda n: self.diffs[n]["max_rel"])
        self.assertEqual(worst, "o1p_min")
        self.assertEqual(self.diffs[worst]["corner"], "ff/vclk=1.980_vdda=1.980V/125C")
        self.assertEqual(f"{self.diffs[worst]['pex'] * 1000:.1f}", "81.5")
        self.assertEqual(f"{self.diffs[worst]['baseline'] * 1000:.1f}", "8.4")
        self.assertIn("81.5 mV against 8.4 mV", self.block)


if __name__ == "__main__":
    unittest.main()
