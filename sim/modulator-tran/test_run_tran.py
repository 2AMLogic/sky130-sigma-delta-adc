"""Tests for the short full-modulator transient bench. Run:
python3 -I -m unittest discover -s sim/modulator-tran -p 'test_*.py'

No fleet, no ngspice, no klt: every test works on synthetic klt sim reports, so
no run is repeated and the committed samples are never touched. The one
exception is `RecordBindings`, which reads the committed `record.json` only to
re-derive its deck/request hashes against the committed tree.

What is pinned here:

- A missing anchor, a missing scalar measurement, a short per-clock sample set,
  a clock that did not run at fs, and two power routes that disagree each
  refuse the record (issue #94's rule for this bench: a partial or failed batch
  submit must not become a record).
- A same-count substitution -- the 27 C tt anchor's corner replaced by a
  125 C one at the same voltage, corner ID updated to match -- refuses it
  too: coverage is anchor identities, not a row count (issue #393, the
  shared rule in settling_common).
- A corner that *fails* a limit is still recorded, and recorded as failing --
  the opposite of a missing corner, and what the issue asks for.
- The request is what the record says it is: 7 DR-002 anchors with `vclk`
  swept alongside `vdda`, the three graded spec rows carrying both `limits`
  and `spec_row`, a coherent tone, per-clock sample cards on every recorded
  clock, and every `cycle_mean`/`energy` signal named in `save_vectors`
  (klt only auto-saves vectors named by `expr`/`spice`/`crossings`).
- The record binds itself to the tree: `deck_sha256`/`request_sha256` equal
  the sha256 of the committed deck and request. The design-netlist hashes are
  deliberately unbound -- a mismatch there is the record's signal that it
  describes an older netlist, not a failure.
- The per-clock reduction: the sampling grid, the analytic u[n], and the
  bitstream polarity.
"""
import contextlib
import hashlib
import io
import json
import math
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

HERE = pathlib.Path(__file__).resolve().parent
# `sim/` is not on sys.path under `python3 -I`: isolated mode drops CWD and
# PYTHONPATH, and `discover -s sim/modulator-tran` puts only the bench directory
# there. run_tran.py inserts it once loaded, which is too late for this import.
sys.path.insert(0, str(HERE.parent))

import runner_test_common as rtc                                    # noqa: E402

RUNNER = rtc.load_runner("run_tran_under_test", HERE / "run_tran.py")
RUNNER.klt_version = rtc.fake_klt_version
MK = sys.modules["make_request"]          # put on sys.path by run_tran.py above
REQUEST = json.loads((HERE / "request.json").read_text())
ANCHOR_IDS = tuple(f"{p}/vclk={v:.3f}_vdda={v:.3f}V/{t:g}C"
                   for p, v, t in MK.ANCHOR_POINTS)

WINDOW_S = MK.N_REC * MK.TPER


def scalars(**over):
    """A plausible set of scalar measurement values for one anchor."""
    p_vdda = 4.7e-4
    v = {k: 1.0 for k in RUNNER.KEYS}
    v.update({
        "vdda_v": 1.8,
        "p_ana": 4.8e-4, "p_vdda": p_vdda, "p_ref": 1.3e-5, "p_vcm": 3.8e-7,
        "e_vdda": p_vdda * WINDOW_S, "e_vrefp": 2.5e-11,
        "e_vrefn": -5.0e-12, "e_vvcm": 5.9e-13,
        "o1_max": 1.1, "o1_min": -1.0, "o1_swing_pp": 2.1,
        "o2_max": 0.6, "o2_min": -0.8, "o2_swing_pp": 1.4,
        "o1p_max": 1.47, "o1p_min": 0.41, "o2p_max": 1.21, "o2p_min": 0.52,
        "phi1_edges": MK.N_REC, "bs_edges": 500, "bs_mean": 0.9,
    })
    v.update(over)
    return v


def report_corner(cid, n_clocks=None, status="pass", rec_clocks=MK.REC_CLOCKS, **over):
    """One `corners[]` entry of a klt sim report, as `extract` consumes it."""
    n_clocks = len(rec_clocks) if n_clocks is None else n_clocks
    proc, _, temp = cid.split("/")
    vdda = float(cid.split("vdda=")[1].split("V")[0])
    vals = scalars(**over)
    ms = []
    for name, value in vals.items():
        ms.append({"name": name, "value": value, "status": "pass"})
    ms.append({"name": "bs_edges", "value": vals["bs_edges"], "status": "pass",
               "crossings": {"times": [1e-6, 2e-6], "edges": ["rise", "fall"],
                             "truncated": False}})
    for i, k in enumerate(rec_clocks[:n_clocks]):
        ms.append({"name": f"sb_{k:05d}", "value": vdda if i % 2 else 0.0})
        ms.append({"name": f"s1_{k:05d}", "value": 0.1 * ((i % 7) - 3)})
        ms.append({"name": f"s2_{k:05d}", "value": 0.05 * ((i % 5) - 2)})
    return {"corner_id": cid, "process": proc, "supply_v": {"vdda": vdda},
            "temperature_c": float(temp.rstrip("C")), "status": status,
            "measurements": ms, "diagnostics": []}


def report(n_anchors=len(ANCHOR_IDS), n_clocks=None, **over):
    return {"corners": [report_corner(cid, n_clocks, **over)
                        for cid in ANCHOR_IDS[:n_anchors]],
            "environment": {"engine_version": "46"}, "measurements": []}


refuses = rtc.call


class RecordGates(unittest.TestCase):
    def setUp(self):
        self.corners, self.samples = RUNNER.extract(report())

    def test_complete_run_passes_every_gate(self):
        self.assertTrue(RUNNER.anchors_complete(self.corners))
        self.assertTrue(RUNNER.scalars_present(self.corners))
        self.assertTrue(RUNNER.samples_present(self.samples))
        self.assertTrue(RUNNER.clock_ran_at_fs(self.corners))
        self.assertTrue(RUNNER.power_routes_agree(self.corners, WINDOW_S))

    def test_missing_anchor_is_refused(self):
        corners, _ = RUNNER.extract(report(n_anchors=6))
        ok, err = refuses(RUNNER.anchors_complete, corners)
        self.assertFalse(ok)
        self.assertIn("6 of 7 DR-002 anchor points", err)

    def test_same_count_substitution_is_refused(self):
        rep = report()
        for vdda, temp in [(1.8, 125), (1.8, 27.5), (1.8004, 27)]:
            with self.subTest(vdda=vdda, temp=temp):
                rep["corners"][0] = report_corner(f"tt/vclk={vdda}_vdda={vdda}V/{temp}C")
                corners, samples = RUNNER.extract(rep)
                self.assertEqual(len(corners), len(ANCHOR_IDS))
                self.assertTrue(RUNNER.scalars_present(corners))
                self.assertTrue(RUNNER.samples_present(samples))
                self.assertTrue(RUNNER.clock_ran_at_fs(corners))
                self.assertTrue(RUNNER.power_routes_agree(corners, WINDOW_S))
                ok, err = refuses(RUNNER.anchors_complete, corners)
                self.assertFalse(ok)
                self.assertIn("missing: [('tt', 1.8, 27)]", err)
                key = ("tt", vdda, float(temp))
                self.assertIn(f"unexpected: [{key!r}]", err)

    def test_missing_scalar_measurement_is_refused(self):
        # A fleet job that dies still returns one entry per point, so the
        # count gate alone would let an empty grid become a record.
        corners, _ = RUNNER.extract(report(p_ana=None))
        self.assertTrue(RUNNER.anchors_complete(corners))
        ok, err = refuses(RUNNER.scalars_present, corners)
        self.assertFalse(ok)
        self.assertIn("p_ana", err)
        self.assertIn("no record is written", err)

    def test_short_sample_set_is_refused(self):
        _, samples = RUNNER.extract(report(n_clocks=MK.N_REC - 1))
        ok, err = refuses(RUNNER.samples_present, samples)
        self.assertFalse(ok)
        self.assertIn("incomplete per-clock sample set", err)

    def test_clock_that_did_not_run_at_fs_is_refused(self):
        corners, _ = RUNNER.extract(report(phi1_edges=MK.N_REC - 2))
        ok, err = refuses(RUNNER.clock_ran_at_fs, corners)
        self.assertFalse(ok)
        self.assertIn("not clocked at fs", err)

    def test_disagreeing_power_routes_are_refused(self):
        # The energy integral and the cycle-aligned mean are different code on
        # different vectors; if they disagree, one is not measuring P(VDDA).
        corners, _ = RUNNER.extract(report(e_vdda=4.7e-4 * WINDOW_S * 1.05))
        ok, err = refuses(RUNNER.power_routes_agree, corners, WINDOW_S)
        self.assertFalse(ok)
        self.assertIn("disagree", err)

    def test_agreeing_power_routes_pass(self):
        corners, _ = RUNNER.extract(
            report(e_vdda=4.7e-4 * WINDOW_S * (1 + RUNNER.POWER_ROUTE_TOL / 2)))
        self.assertTrue(RUNNER.power_routes_agree(corners, WINDOW_S))

    def test_failing_corner_is_recorded_as_failing_not_dropped(self):
        rep = report()
        rep["corners"][3]["status"] = "fail"
        corners, samples = RUNNER.extract(rep)
        # Every admission gate still passes: the corner was simulated.
        self.assertTrue(RUNNER.anchors_complete(corners))
        self.assertTrue(RUNNER.scalars_present(corners))
        self.assertTrue(RUNNER.clock_ran_at_fs(corners))
        rec = RUNNER.build_record(
            {"corners": corners, "samples_index": {}},
            "open_pdks test", {"open_pdks_revision": "deadbeef"},
            {"engine_version": "46"}, WINDOW_S)
        self.assertEqual(len(rec["corners"]), 7)
        self.assertEqual(rec["summary"]["fail"], 1)
        self.assertFalse(rec["pass"])


class ChopperClock(unittest.TestCase):
    def measure(self, positive, negative, truncated=False):
        def edges(times, cut=False):
            return {"crossings": {"times": times, "truncated": cut}}
        m = {"phi1_edges": edges([0, 1, 2, 3]), "chop_pos_edges": edges(positive, truncated),
             "chop_neg_edges": edges(negative)}
        with mock.patch.object(RUNNER.B, "N_REC", 4), mock.patch.object(RUNNER.B, "TPER", 1):
            return RUNNER.chop_transitions(m)

    def test_matched_short_requests_share_bias_samples_and_limits(self):
        with tempfile.TemporaryDirectory() as tmp:
            configs = [RUNNER.staged_bench(pathlib.Path(tmp), False, chopped)
                       for chopped in (False, True)]
            ref, candidate = [json.loads(b.REQUEST.read_text()) for b in configs]
            for b in configs:
                self.assertEqual(b.IBIAS_UA, 10)
                self.assertIn("Ibias vdda ibias 10u", b.DECK.read_text())
                self.assertEqual(b.N_REC, 1024)
            self.assertEqual(configs[0].MODULATOR, RUNNER.NETLISTS["modulator_netlist_sha256"])
            self.assertEqual(configs[1].MODULATOR, RUNNER.CHOP_MODULATOR)
            self.assertEqual(ref["corners"], candidate["corners"])
            self.assertEqual(ref["analysis"], candidate["analysis"])
            expected = [m for m in candidate["measurements"] if not m["name"].startswith("chop_")]
            self.assertEqual(ref["measurements"], expected)

    def test_each_polarity_can_start_the_window(self):
        for p, n in [([0.25, 2.25], [1.25, 3.25]), ([1.25, 3.25], [0.25, 2.25])]:
            result = self.measure(p, n)
            self.assertTrue(result["alternates_each_clock"])
            self.assertEqual(result["delay_after_phi1_rise_s"], [0.25, 0.25])

    def test_missed_repeated_mistimed_and_truncated_edges_refuse(self):
        for p, n, cut in [([0.2], [1.2, 3.2], False), ([0.2, 1.2], [2.2, 3.2], False),
                          ([0.2, 2.2], [0.8, 3.2], False), ([0.2, 2.2], [1.2, 3.2], True)]:
            with self.subTest(p=p, n=n, cut=cut):
                result = self.measure(p, n, cut)
                self.assertFalse(result["alternates_each_clock"])
                self.assertIsNone(result["delay_after_phi1_rise_s"])


class PerClockReduction(unittest.TestCase):
    def test_sampling_grid_is_the_clock_falling_edge(self):
        # Clock k's falling 50 % crossing: half a period after its rising one.
        for k in (MK.N_SETTLE, MK.N_SETTLE + MK.N_REC - 1):
            self.assertAlmostEqual(MK.sample_time(k),
                                   MK.TRISE0 + (k + 0.5) * MK.TPER, places=15)
        self.assertLess(MK.sample_time(MK.REC_CLOCKS[-1]), MK.T_END)
        self.assertGreater(MK.sample_time(MK.REC_CLOCKS[0]), MK.T_REC0)

    def test_u_is_the_analytic_tone_at_the_sample_instant(self):
        _, samples = RUNNER.extract(report())
        s = samples[ANCHOR_IDS[0]]
        self.assertEqual(len(s["u_diff_v"]), MK.N_REC)
        for i in (0, 17, MK.N_REC - 1):
            t = MK.sample_time(MK.REC_CLOCKS[i])
            want = 2 * MK.AMP_SE_V * math.sin(2 * math.pi * MK.FIN_HZ * t)
            self.assertAlmostEqual(s["u_diff_v"][i], want, places=8)
        self.assertLessEqual(max(abs(x) for x in s["u_diff_v"]),
                             2 * MK.AMP_SE_V + 1e-12)

    def test_bitstream_polarity_is_thresholded_at_half_vdda(self):
        rep = report()
        c = rep["corners"][0]
        by = {m["name"]: m for m in c["measurements"]}
        by[f"sb_{MK.REC_CLOCKS[0]:05d}"]["value"] = 1.79
        by[f"sb_{MK.REC_CLOCKS[1]:05d}"]["value"] = 0.01
        _, samples = RUNNER.extract(rep)
        y = samples[ANCHOR_IDS[0]]["y"]
        self.assertEqual(y[0], 1)
        self.assertEqual(y[1], -1)

    def test_runtime_is_carried_into_the_record(self):
        rep = report()
        for i, c in enumerate(rep["corners"]):
            c["runtime_s"] = 600.0 + 10 * i
        corners, _ = RUNNER.extract(rep)
        rec = RUNNER.build_record(
            {"corners": corners, "samples_index": {}},
            "open_pdks test", {"open_pdks_revision": "deadbeef"},
            {"engine_version": "46"}, WINDOW_S)
        self.assertEqual(rec["summary"]["slowest_corner_runtime_s"][0], 660.0)

    def test_samples_file_round_trips(self):
        # The committed samples files are what the cross-check reads, and the
        # record binds them by sha256, so the compacting must be lossless.
        _, samples = RUNNER.extract(report())
        s = samples[ANCHOR_IDS[0]]
        self.assertEqual(json.loads(RUNNER.dump_samples(s)), s)
        text = RUNNER.dump_samples(s)
        self.assertNotIn("@@", text)
        # one line per array, not one line per number
        self.assertLess(len(text.splitlines()), 40)

    def test_samples_index_binds_each_file_by_hash(self):
        import tempfile
        _, samples = RUNNER.extract(report())
        with tempfile.TemporaryDirectory() as td:
            outdir = pathlib.Path(td) / "samples"
            index = RUNNER.write_samples(samples, outdir)
            self.assertEqual(len(index), len(MK.ANCHOR_POINTS))
            for cid, entry in index.items():
                self.assertEqual(entry["n_clocks"], MK.N_REC)
                self.assertEqual(len(entry["sha256"]), 64)
                # repo-relative, naming the bench's own samples directory
                self.assertTrue(entry["file"].startswith("samples/"))
                self.assertFalse(entry["file"].startswith("samples//"))

    def test_corner_slug_is_a_safe_filename(self):
        for c in report()["corners"]:
            slug = RUNNER.corner_slug(c)
            self.assertNotIn("/", slug)
            self.assertNotIn("=", slug)
        self.assertEqual(
            RUNNER.corner_slug({"process": "ss", "supply_v": {"vdda": 1.62},
                                "temperature_c": -40}),
            "ss-1.620V-m40C")

    def test_slugs_are_unique_across_the_anchor_set(self):
        slugs = [RUNNER.corner_slug(c) for c in report()["corners"]]
        self.assertEqual(len(set(slugs)), len(MK.ANCHOR_POINTS))


class RequestShape(unittest.TestCase):
    def test_committed_request_matches_make_request(self):
        # The record names request.json's sha256; a stale committed request
        # would make that provenance a lie.
        self.assertEqual(REQUEST, MK.build_request())
        self.assertEqual((HERE / MK.DECK).read_text(), MK.build_deck())

    def test_committed_requests_serialize_byte_identically(self):
        for is_long, name in ((False, "request.json"), (True, MK.REQUEST_LONG)):
            with self.subTest(long=is_long):
                fresh = (json.dumps(MK.build_request(long=is_long), indent=2) + "\n").encode()
                self.assertEqual((HERE / name).read_bytes(), fresh)

    def test_shared_builder_option_and_batch_defaults_reach_the_request(self):
        real = MK.request

        def builder_with_extra_defaults(*args, **kw):
            r = real(*args, **kw)
            r["options"]["keep_artifacts"] = True
            r["batch"]["capacity_wait_s"] = 999
            r["batch"]["max_retries"] = 3
            return r

        with mock.patch.object(MK, "request", builder_with_extra_defaults):
            for is_long in (False, True):
                with self.subTest(long=is_long):
                    r = MK.build_request(long=is_long)
                    self.assertTrue(r["options"]["keep_artifacts"])
                    self.assertEqual(r["batch"]["capacity_wait_s"], 999)
                    self.assertEqual(r["batch"]["max_retries"], 3)

    def test_seven_anchors_with_vclk_swept_alongside_vdda(self):
        units = REQUEST["corners"]["units"]
        self.assertEqual(len(units), len(MK.ANCHOR_POINTS))
        for u, (p, v, t) in zip(units, MK.ANCHOR_POINTS):
            self.assertEqual(u["process"], p)
            self.assertEqual(u["temperature_c"], t)
            self.assertEqual(u["supply_v"], {"vdda": v, "vclk": v})
        # corners.supply_waveforms requires its entries to be a supply_v key
        # of every unit, which is why vclk is there at all.
        self.assertEqual(REQUEST["corners"]["supply_waveforms"], ["vclk"])

    def test_graded_rows_carry_both_limits_and_spec_row(self):
        graded = {m["name"]: m for m in REQUEST["measurements"] if "spec_row" in m}
        self.assertEqual(
            {n: (m["spec_row"], sorted(m["limits"])) for n, m in graded.items()},
            {"p_ana": ("13", ["max"]),
             "o1_swing_pp": ("11", ["max"]),
             "o2_swing_pp": ("11", ["max"]),
             "phi1_edges": ("5", ["max", "min"]),
             "bs_edges": ("5", ["max", "min"])})
        self.assertEqual(graded["p_ana"]["limits"]["max"], MK.P_ANA_MAX_W)
        self.assertEqual(graded["o1_swing_pp"]["limits"]["max"], MK.SWING_MAX_VPP)

    def test_tone_is_coherent_over_the_recorded_window(self):
        cycles = MK.FIN_HZ * MK.N_REC * MK.TPER
        self.assertAlmostEqual(cycles, MK.CYCLES, places=9)
        self.assertEqual(math.gcd(MK.CYCLES, MK.N_REC), 1)
        self.assertLess(MK.FIN_HZ, 20e3)      # inside spec row 1's band

    def test_amplitude_is_minus_6_dbfs_of_the_differential_reference(self):
        self.assertAlmostEqual(
            20 * math.log10(2 * MK.AMP_SE_V / MK.VREF_DIFF_V),
            MK.AMP_DBFS, places=9)

    def test_one_sample_card_per_recorded_clock_per_signal(self):
        cards = [m for m in REQUEST["measurements"] if "spice" in m]
        self.assertEqual(len(cards), 3 * MK.N_REC)
        for tag in ("sb", "s1", "s2"):
            names = {m["name"] for m in cards if m["name"].startswith(tag + "_")}
            self.assertEqual(names,
                             {f"{tag}_{k:05d}" for k in MK.REC_CLOCKS})
        for m in cards:
            self.assertIn(" FIND ", m["spice"])
            self.assertIn(" AT=", m["spice"])

    def test_measurements_are_the_scalar_cards_then_the_sample_cards(self):
        # The scalar cards are defined once and split from the per-clock block
        # (issue #550): the request is the one followed by the other, at either
        # record length.
        for n_rec in (MK.N_REC, MK.N_REC_LONG):
            with self.subTest(n_rec=n_rec):
                scalars = MK.scalar_measurements(n_rec)
                samples = MK.sample_measurements(n_rec)
                self.assertEqual(MK.measurements(n_rec), scalars + samples)
                self.assertEqual(len(scalars), 22)
                self.assertEqual(len(samples), 3 * n_rec)
                self.assertFalse(any("spice" in m for m in scalars))
                self.assertTrue(all("spice" in m for m in samples))
                self.assertEqual([m["name"] for m in scalars],
                                 [m["name"] for m in MK.scalar_measurements()])

    def test_summary_keys_are_the_scalar_card_names_in_request_order(self):
        # Derived from the cards, never hand-listed: a card added to the
        # generator reaches the summary and the presence gate together.
        names = tuple(m["name"] for m in MK.scalar_measurements())
        self.assertEqual(len(set(names)), len(names))
        self.assertEqual(RUNNER.KEYS, names)
        self.assertEqual(REQUEST["measurements"][:len(names)], list(MK.scalar_measurements()))
        self.assertFalse(any("spice" in m for m in REQUEST["measurements"][:len(names)]))

    def test_measurement_windows_lie_inside_the_transient(self):
        self.assertLess(MK.T_REC1, MK.T_END)
        args = REQUEST["analysis"]["args"].split()
        self.assertAlmostEqual(float(args[1]), MK.T_END, places=12)
        for m in REQUEST["measurements"]:
            for form in ("cycle_mean", "energy", "crossings"):
                w = m.get(form)
                if not w:
                    continue
                self.assertGreaterEqual(w.get("from", 0.0), 0.0)
                self.assertLessEqual(w.get("to", MK.T_REC1), MK.T_END)

    def test_cycle_mean_spans_the_whole_record(self):
        for m in REQUEST["measurements"]:
            if "cycle_mean" in m:
                self.assertEqual(m["cycle_mean"]["cycles"], MK.N_REC)
                self.assertEqual(m["cycle_mean"]["align"], "v(clk)-0.5*v(vdda)")

    def test_save_vectors_covers_the_signals_klt_does_not_auto_save(self):
        # klt adds vectors named by expr / spice / crossings.signal itself, but
        # not those named by cycle_mean or energy -- a `save` card that dropped
        # them would make those measurements error out on the fleet.
        saved = {v.lower() for v in REQUEST["options"]["save_vectors"]}
        for m in REQUEST["measurements"]:
            if "cycle_mean" in m:
                self.assertIn(m["cycle_mean"]["signal"].lower(), saved)
                for tok in ("v(clk)", "v(vdda)"):
                    self.assertIn(tok, saved)
            if "energy" in m:
                self.assertIn(m["energy"]["voltage"].lower(), saved)
                self.assertIn(f"i({m['energy']['source']})".lower(), saved)

    def test_batch_submission_waits_for_capacity(self):
        self.assertEqual(REQUEST["backend"], "batch")
        self.assertGreaterEqual(REQUEST["batch"]["capacity_wait_s"], 600)

    def test_deck_includes_exactly_the_three_prescribed_netlists(self):
        deck = (HERE / MK.DECK).read_text()
        includes = [ln.split('"')[1] for ln in deck.splitlines()
                    if ln.startswith(".include")]
        self.assertEqual(includes, ["../../design/ota/ota_fd.spice",
                                    "../../design/modulator/comparator/comparator.spice",
                                    "../../design/modulator/modulator.spice"])
        # design/modulator/README.md: modulator.spice already defines both.
        self.assertNotIn("design/integrator/integrator.spice", deck)
        self.assertNotIn("design/clkgen/clkgen.spice", deck)

    def test_record_length_is_stated_in_clocks_and_output_samples(self):
        rec = RUNNER.build_record(
            {"corners": RUNNER.extract(report())[0], "samples_index": {}},
            "open_pdks test", {"open_pdks_revision": "deadbeef"},
            {"engine_version": "46"}, WINDOW_S)
        rl = rec["record_length"]
        self.assertEqual(rl["modulator_clocks"], MK.N_REC)
        self.assertEqual(rl["output_samples_at_osr_128"], MK.N_REC / 128)
        self.assertEqual(rl["settling_clocks_discarded"], MK.N_SETTLE)
        self.assertIn("Cost", rl["chosen_because"])
        self.assertFalse(rec["sndr"]["computed"])
        self.assertIn("subset", rec["corner_set"]["subset_statement"])
        self.assertIn("simulated", rec["result_kind"])


class RecordBindings(unittest.TestCase):
    def test_record_binds_the_committed_deck_and_request(self):
        # record.json's first binding is the deck and request it simulated:
        # both are the bench's own files and cannot change without a re-run,
        # so a mismatch can only mean a post-run edit (a comment-only one broke
        # this once and was indistinguishable from real drift). The three
        # design-netlist hashes are deliberately NOT tested here: a mismatch
        # there is the record's own signal that it describes an older netlist
        # (#106), not an error.
        import hashlib
        record = json.loads((HERE / "record.json").read_text())
        self.assertEqual(
            record["deck_sha256"],
            hashlib.sha256((HERE / MK.DECK).read_bytes()).hexdigest())
        self.assertEqual(
            record["request_sha256"],
            hashlib.sha256((HERE / "request.json").read_bytes()).hexdigest())


LONG_WINDOW_S = MK.N_REC_LONG * MK.TPER


def long_report(n_anchors=len(ANCHOR_IDS)):
    """A klt sim report shaped like the long bench's: the same scalars, but
    per-clock sample cards on the long bench's clock range (64..4159)."""
    def corner(cid):
        proc, _, temp = cid.split("/")
        vdda = float(cid.split("vdda=")[1].split("V")[0])
        vals = scalars()
        vals["e_vdda"] = vals["p_vdda"] * LONG_WINDOW_S
        vals["phi1_edges"] = MK.N_REC_LONG
        vals["bs_edges"] = 2000
        ms = [{"name": k, "value": v, "status": "pass"} for k, v in vals.items()]
        ms.append({"name": "bs_edges", "value": vals["bs_edges"], "status": "pass",
                   "crossings": {"times": [1e-6, 2e-6], "edges": ["rise", "fall"],
                                 "truncated": False}})
        for i, k in enumerate(MK.LONG.REC_CLOCKS):
            ms.append({"name": f"sb_{k:05d}", "value": vdda if i % 2 else 0.0})
            ms.append({"name": f"s1_{k:05d}", "value": 0.1 * ((i % 7) - 3)})
            ms.append({"name": f"s2_{k:05d}", "value": 0.05 * ((i % 5) - 2)})
        return {"corner_id": cid, "process": proc, "supply_v": {"vdda": vdda},
                "temperature_c": float(temp.rstrip("C")), "status": "pass",
                "measurements": ms, "diagnostics": []}
    return {"corners": [corner(cid) for cid in ANCHOR_IDS[:n_anchors]],
            "environment": {"engine_version": "46"}, "measurements": []}


class LongBenchRequest(unittest.TestCase):
    """The long-record bench (DR-001 corrigendum 01, issue #290): its own
    deck/request/samples/record files and its own fleet budget, with the
    committed 1024-clock bench untouched. What is pinned here:

    - the committed request_long.json / modulator_tran_long.cir are what
      make_request.py --long generates;
    - the long deck is electrically identical to the short deck (only the
      coherence comment line moves), so the length change cannot silently
      change the circuit;
    - the tone is coherent and lands on an exact integer bin (12 over 4096
      clocks = 15 kHz = bin 12 at 1250 Hz);
    - the fleet budget fits the whole-job ceiling (3300 s x 1 unit + 120
      <= 3600 s), one corner per job, and the submit waits for capacity;
    - the admission gates are parameterized: a complete 4096-clock report
      passes them, and a short one is refused;
    - the long record carries the corrigendum's identity, not the short
      bench's."""

    def test_committed_long_request_matches_make_request(self):
        self.assertEqual(MK.build_request(long=True),
                         json.loads((HERE / MK.REQUEST_LONG).read_text()))

    def test_committed_long_deck_matches_make_request(self):
        self.assertEqual(MK.build_deck(long=True),
                         (HERE / MK.DECK_LONG).read_text())

    def test_long_deck_is_electrically_identical_to_the_short_deck(self):
        short = (HERE / MK.DECK).read_text().splitlines()
        long_deck = (HERE / MK.DECK_LONG).read_text().splitlines()
        self.assertEqual(len(short), len(long_deck))
        diff = [(a, b) for a, b in zip(short, long_deck) if a != b]
        self.assertEqual(len(diff), 1, "only the coherence comment may differ")
        self.assertIn("12 whole cycles over the 4096 recorded", diff[0][1])
        self.assertTrue(all(b.lstrip().startswith("*") for _, b in diff),
                        "the differing line must be a comment")

    def test_tone_is_coherent_and_lands_on_an_exact_integer_bin(self):
        fin = MK.CYCLES_LONG * MK.FS_HZ / MK.N_REC_LONG
        self.assertEqual(fin, 15000.0)
        bin_bw = MK.FS_HZ / MK.N_REC_LONG
        self.assertEqual(bin_bw, 1250.0)
        self.assertEqual(fin / bin_bw, 12.0)
        self.assertEqual(MK.CYCLES_LONG, 12)

    def test_one_corner_per_job_inside_the_whole_job_ceiling(self):
        req = json.loads((HERE / MK.REQUEST_LONG).read_text())
        batch = req["batch"]
        timeout = req["options"]["timeout_s"]
        self.assertEqual(batch["max_units_per_job"], 1)
        self.assertEqual(timeout, 3300)
        self.assertLessEqual(timeout * batch["max_units_per_job"] + 120, 3600)
        self.assertEqual(batch["capacity_wait_s"], 600)

    def test_long_files_are_distinct_from_the_committed_bench(self):
        # the long bench must never overwrite the committed evidence chain
        self.assertNotEqual(MK.DECK, MK.DECK_LONG)
        self.assertNotEqual(MK.REQUEST, MK.REQUEST_LONG)
        self.assertNotEqual(MK.SAMPLES_DIR, MK.LONG.SAMPLES_DIR)
        self.assertNotEqual(MK.RECORD_NAME, MK.LONG.RECORD_NAME)
        self.assertNotEqual(MK.TAG, MK.LONG.TAG)

    def test_complete_4096_clock_run_passes_every_gate(self):
        corners, samples = RUNNER.extract(long_report(),
                                          rec_clocks=MK.LONG.REC_CLOCKS)
        self.assertTrue(RUNNER.anchors_complete(corners))
        self.assertTrue(RUNNER.scalars_present(corners))
        self.assertTrue(RUNNER.samples_present(samples, n_rec=MK.N_REC_LONG))
        self.assertTrue(RUNNER.clock_ran_at_fs(corners, n_rec=MK.N_REC_LONG))
        self.assertTrue(RUNNER.power_routes_agree(corners, LONG_WINDOW_S))

    def test_short_sample_set_is_refused_at_the_long_length(self):
        _, samples = RUNNER.extract(long_report(), rec_clocks=MK.LONG.REC_CLOCKS)
        for cid in samples:
            for key in ("bs_v", "o1d_v", "o2d_v"):
                samples[cid][key] = samples[cid][key][:-1]
        ok, err = refuses(RUNNER.samples_present, samples, n_rec=MK.N_REC_LONG)
        self.assertFalse(ok)
        self.assertIn("want 4096", err)

    def test_long_record_carries_the_corrigendum_identity(self):
        RUNNER.B = MK.LONG
        self.addCleanup(setattr, RUNNER, "B", MK)
        corners, _ = RUNNER.extract(long_report(), rec_clocks=MK.LONG.REC_CLOCKS)
        rec = RUNNER.build_record(
            {"corners": corners, "samples_index": {}},
            "open_pdks test", {"open_pdks_revision": "deadbeef"},
            {"engine_version": "46"}, LONG_WINDOW_S)
        self.assertEqual(rec["record_length"]["modulator_clocks"], 4096)
        self.assertEqual(rec["record_length"]["output_samples_at_osr_128"], 32.0)
        self.assertIn("corrigendum 01", rec["fixture"])
        self.assertIn("corrigendum 01", rec["evidence_source"])
        self.assertIn("4096", rec["record_length"]["chosen_because"])
        self.assertFalse(rec["sndr"]["computed"])
        self.assertIn("BOTH sides", rec["sndr"]["why_not"])


class LongRecordBindings(unittest.TestCase):
    """record-long.json binds itself to the long bench's own deck/request and
    samples, exactly as record.json does for the short bench -- and the
    committed short record stays the 1024-clock record it has always been."""

    def test_long_record_binds_the_long_deck_and_request(self):
        import hashlib
        record = json.loads((HERE / MK.LONG.RECORD_NAME).read_text())
        self.assertEqual(record["record_length"]["modulator_clocks"],
                         MK.N_REC_LONG)
        self.assertEqual(
            record["deck_sha256"],
            hashlib.sha256((HERE / MK.DECK_LONG).read_bytes()).hexdigest())
        self.assertEqual(
            record["request_sha256"],
            hashlib.sha256((HERE / MK.REQUEST_LONG).read_bytes()).hexdigest())

    def test_long_samples_are_committed_under_samples_long(self):
        import hashlib
        record = json.loads((HERE / MK.LONG.RECORD_NAME).read_text())
        self.assertEqual(len(record["samples"]), len(MK.ANCHOR_POINTS))
        for cid, s in record["samples"].items():
            self.assertTrue(s["file"].startswith(MK.LONG.SAMPLES_DIR + "/"),
                            s["file"])
            self.assertEqual(s["n_clocks"], MK.N_REC_LONG)
            path = HERE / s["file"]
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(),
                             s["sha256"])

    def test_committed_short_record_is_untouched(self):
        record = json.loads((HERE / "record.json").read_text())
        self.assertEqual(record["record_length"]["modulator_clocks"], 1024)
        self.assertIn("samples/", record["samples"][
            "tt/vclk=1.800_vdda=1.800V/27C"]["file"])


class ChangedBiasBench(unittest.TestCase):
    """DR-005 corrigendum 02 (issue #539): the 10 uA long bench is separate
    files from the 5 uA one and differs from it only in the bias source."""

    def test_committed_deck_and_request_match_the_generator(self):
        b = MK.LONG_IB10
        self.assertEqual((HERE / b.DECK).read_text(),
                         MK.build_deck(long=True, ibias_ua=b.IBIAS_UA))
        self.assertEqual(json.loads((HERE / b.REQUEST).read_text()),
                         json.loads(json.dumps(MK.build_request(long=True, ibias_ua=b.IBIAS_UA))))

    def test_only_the_bias_source_differs_electrically(self):
        old, new = ([ln for ln in MK.build_deck(long=True, ibias_ua=u).splitlines()
                     if not ln.startswith("*")] for u in (MK.IBIAS_UA, MK.IBIAS_NEW_UA))
        self.assertEqual([(a, b) for a, b in zip(old, new) if a != b],
                         [("Ibias vdda ibias 5u", "Ibias vdda ibias 10u")])

    def test_no_file_is_shared_with_the_historical_long_bench(self):
        for name in ("DECK", "REQUEST", "SAMPLES_DIR", "RECORD_NAME", "TAG"):
            self.assertNotEqual(getattr(MK.LONG_IB10, name), getattr(MK.LONG, name))


class TransientProvenance(unittest.TestCase):
    PIN = json.loads((HERE.parent / "pdk.json").read_text())

    def identity(self, submitted):
        closure = [{"path": p, "sha256": hashlib.sha256((HERE.parents[1] / p).read_bytes()).hexdigest()}
                   for p in RUNNER.NETLISTS.values()]
        return {"environment": {"netlist_closure": closure,
                                "netlist_sha256": submitted["deck_sha256"]},
                "provenance": {"pdk": {"name": self.PIN["variant"],
                                       "version": self.PIN["sources_stamp"]}}}

    def test_a_report_of_another_netlist_or_pdk_is_refused(self):
        submitted = RUNNER.shas()
        rep = self.identity(submitted)
        self.assertEqual(RUNNER.identity_problems(rep, self.PIN, submitted), [])
        rep["environment"]["netlist_closure"][1]["sha256"] = "0" * 64
        rep["provenance"]["pdk"]["version"] = "open_pdks other"
        self.assertEqual(len(RUNNER.identity_problems(rep, self.PIN, submitted)), 2)
        self.assertEqual(len(RUNNER.identity_problems({}, self.PIN, submitted)), 5)

    def long_identity(self):
        with mock.patch.object(RUNNER, "B", MK.LONG_IB10):
            return RUNNER.shas()

    def run_probe_record(self, tmp, *, swing_limit=1.39, status="fail"):
        parent = json.loads((HERE / MK.LONG_IB10.REQUEST).read_text())
        rep = self.identity(self.long_identity())
        rep["measurements"] = [{"name": m["name"], "limits": m["limits"]}
                               for m in parent["measurements"] if "limits" in m]
        next(m for m in rep["measurements"] if m["name"] == "o1_swing_pp")["limits"] = {
            "max": swing_limit,
        }
        corner = report_corner(ANCHOR_IDS[0], status=status, rec_clocks=MK.LONG_IB10.REC_CLOCKS,
                               o1_swing_pp=3.367672, o2_swing_pp=1.2, phi1_edges=MK.N_REC_LONG,
                               e_vdda=4.7e-4 * MK.LONG_IB10.TPER * MK.N_REC_LONG)
        corner["supply_v"]["vclk"] = 1.8
        grades = RUNNER.measurement_map(corner)
        grades["o1_swing_pp"]["status"] = status
        grades["bs_edges"]["status"] = "pass"
        rep["corners"] = [corner]

        def klt(cmd, **kwargs):
            executed = pathlib.Path(cmd[2]).read_bytes()
            self.executed_sha = hashlib.sha256(executed).hexdigest()
            self.assertEqual(json.loads(executed), {
                **parent, "backend": "local",
                "corners": {**parent["corners"], "units": parent["corners"]["units"][:1]},
            })
            report_artifact = pathlib.Path(cmd[cmd.index("--report-out") + 1])
            text = json.dumps(rep)
            report_artifact.write_text(text)
            return mock.Mock(stdout=text, stderr="")

        out = tmp / "nominal.json"
        argv = ["run_tran.py", "--long", "--ibias-total-ua", "10", "--probe",
                "--record", "--record-name", str(out)]
        with mock.patch.object(sys, "argv", argv), mock.patch.object(RUNNER, "B", MK), \
                mock.patch.object(RUNNER, "ARTIFACTS", tmp / "artifacts"), \
                mock.patch.object(RUNNER, "require_pinned_stamp", return_value=(tmp, self.PIN["sources_stamp"])), \
                mock.patch.object(RUNNER.sc.subprocess, "run", side_effect=klt):
            code = RUNNER.main()
        return code, out

    def test_nominal_report_with_looser_limit_is_refused_before_writing(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = pathlib.Path(td)
            code, out = self.run_probe_record(tmp, swing_limit=4.0, status="pass")
            self.assertEqual(code, 1)
            self.assertFalse(out.exists())
            self.assertFalse((tmp / "samples-nominal").exists())

    def test_nominal_report_with_wrong_verdict_is_refused_even_with_correct_limits(self):
        with tempfile.TemporaryDirectory() as td:
            code, out = self.run_probe_record(pathlib.Path(td), status="pass")
            self.assertEqual(code, 1)
            self.assertFalse(out.exists())

    def test_bound_failing_run_writes_evidence_and_exits_one(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = pathlib.Path(td)
            code, out = self.run_probe_record(tmp)
            self.assertEqual(code, 1)
            rec = json.loads(out.read_text())
            self.assertFalse(rec["pass"])
            self.assertEqual(rec["corner_set"]["points"], 1)
            self.assertEqual(rec["executed_request_sha256"], self.executed_sha)
            self.assertEqual(rec["grid_request_sha256"], self.long_identity()["request_sha256"])
            req, = (tmp / "artifacts").glob("*/request-*.json")
            rep, = (tmp / "artifacts").glob("*/report-*.json")
            self.assertEqual(rec["executed_request_sha256"], RUNNER.sha256(req))
            self.assertEqual(rec["report_sha256"], RUNNER.sha256(rep))
            sample = rec["samples"][ANCHOR_IDS[0]]
            self.assertEqual(sample["sha256"], RUNNER.sha256(tmp / sample["file"]))

    def test_pdk_pin_and_the_saved_report_provenance_both_gate_replay(self):
        submitted = self.long_identity()
        old_stamp = self.PIN["sources_stamp"]
        new_stamp = "open_pdks different pin"
        pin = {**self.PIN, "sources_stamp": new_stamp}
        with tempfile.TemporaryDirectory() as td:
            tmp = pathlib.Path(td)
            (tmp / "sim").mkdir()
            (tmp / "sim/pdk.json").write_text(json.dumps(pin))
            part = tmp / f"{MK.LONG_IB10.TAG}.json"
            out = tmp / "record.json"
            argv = ["run_tran.py", "--long", "--ibias-total-ua", "10",
                    "--record", "--record-name", str(out)]
            for key_stamp, provenance_stamp in ((old_stamp, old_stamp), (new_stamp, old_stamp),
                                                (new_stamp, new_stamp)):
                with self.subTest(key_stamp=key_stamp, provenance_stamp=provenance_stamp):
                    rep = self.identity(submitted)
                    rep["provenance"]["pdk"]["version"] = provenance_stamp
                    rep["environment"]["remote"] = {"fleet": [{
                        "job_id": "cached", "worker_environment": {
                            "pdk": {"variant": self.PIN["variant"], "stamp_text": old_stamp},
                        },
                    }]}
                    part.write_text(json.dumps({**submitted, "pdk_sources_stamp": key_stamp,
                                                **rep}))
                    with mock.patch.object(sys, "argv", argv), mock.patch.object(RUNNER, "B", MK), \
                            mock.patch.object(RUNNER, "REPO", tmp), \
                            mock.patch.object(RUNNER, "PARTIALS", tmp), \
                            mock.patch.object(RUNNER, "SCRATCH", tmp / "scratch"), \
                            mock.patch.object(RUNNER, "shas", return_value=submitted), \
                            mock.patch.object(RUNNER, "require_pinned_stamp", return_value=(tmp, new_stamp)), \
                            mock.patch.object(RUNNER, "run_klt", return_value=None) as submit:
                        self.assertEqual(RUNNER.main(), 1)
                    self.assertEqual(submit.call_count, int(key_stamp != new_stamp))
                    self.assertFalse(out.exists())

    def anchor_report(self, *, swing_limit=1.39, o1_grade="fail"):
        rep = long_report()
        rep.update(self.identity(self.long_identity()))
        rep["measurements"] = [
            {"name": m["name"], "limits": m["limits"]}
            for m in MK.scalar_measurements(MK.N_REC_LONG) if "limits" in m
        ]
        next(m for m in rep["measurements"] if m["name"] == "o1_swing_pp")["limits"] = {
            "max": swing_limit,
        }
        for c in rep["corners"]:
            c["supply_v"]["vclk"] = c["supply_v"]["vdda"]
            measurements = RUNNER.measurement_map(c)
            measurements["o1_swing_pp"]["status"] = o1_grade
            measurements["o2_swing_pp"]["value"] = 1.2
            c["status"] = o1_grade
        return rep

    def run_anchors(self, tmp, rep, *args, name="record-a.json"):
        out = tmp / name
        submit = mock.Mock(return_value=None if rep is None else (rep, {}))
        argv = ["run_tran.py", "--long", "--ibias-total-ua", "10", "--record",
                "--record-name", str(out), *args]
        err = io.StringIO()
        with mock.patch.object(sys, "argv", argv), mock.patch.object(RUNNER, "B", MK), \
                mock.patch.object(RUNNER, "PARTIALS", tmp / "partials"), \
                mock.patch.object(RUNNER, "SCRATCH", tmp / "partials/klt-run"), \
                mock.patch.object(RUNNER, "ARTIFACTS", tmp / "artifacts"), \
                mock.patch.object(RUNNER, "require_pinned_stamp",
                                  return_value=(tmp, self.PIN["sources_stamp"])), \
                mock.patch.object(RUNNER, "run_klt", submit), \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            code = RUNNER.main()
        return code, out, err.getvalue(), submit

    def partial_path(self, tmp):
        return tmp / "partials" / f"{MK.LONG_IB10.TAG}.json"

    def test_anchor_request_with_looser_limit_is_refused_before_submission(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = pathlib.Path(td)
            bench = tmp / "bench"
            bench.mkdir()
            parent = json.loads((HERE / MK.LONG_IB10.REQUEST).read_text())
            next(m for m in parent["measurements"] if m["name"] == "o1_swing_pp")["limits"] = {
                "max": 4.0,
            }
            (bench / MK.LONG_IB10.REQUEST).write_text(json.dumps(parent))
            (bench / MK.LONG_IB10.DECK).write_bytes((HERE / MK.LONG_IB10.DECK).read_bytes())
            rep = self.anchor_report(swing_limit=4.0, o1_grade="pass")
            with mock.patch.object(RUNNER, "HERE", bench):
                code, out, err, submit = self.run_anchors(tmp, rep)
            self.assertEqual(code, 1)
            self.assertIn("anchor request measurement limits differ", err)
            self.assertFalse(out.exists())
            submit.assert_not_called()

    def test_anchor_report_limits_and_grades_are_checked_before_caching(self):
        for rep, message in (
            (self.anchor_report(swing_limit=4.0, o1_grade="pass"), "report measurement limits differ"),
            (self.anchor_report(o1_grade="pass"), "grade conflicts"),
        ):
            with self.subTest(message=message), tempfile.TemporaryDirectory() as td:
                tmp = pathlib.Path(td)
                code, out, err, _ = self.run_anchors(tmp, rep)
                self.assertEqual(code, 1)
                self.assertIn(message, err)
                self.assertFalse(out.exists())
                self.assertFalse(self.partial_path(tmp).exists())
                self.assertFalse((tmp / "samples-record-a").exists())

    def test_failing_anchors_are_recorded_and_named_samples_are_append_only(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = pathlib.Path(td)
            first = self.anchor_report()
            code, out, err, _ = self.run_anchors(tmp, first)
            self.assertEqual(code, 1, err)
            rec = json.loads(out.read_text())
            self.assertFalse(rec["pass"])
            self.assertEqual(rec["summary"]["fail"], 7)
            self.assertEqual(rec["limits"]["swing_max_Vpp"], 1.39)
            second = self.anchor_report()
            next(m for m in second["corners"][0]["measurements"]
                 if m["name"].startswith("s1_"))["value"] = 0.9
            code, other, err, submit = self.run_anchors(tmp, second, "--resume", name="record-b.json")
            self.assertEqual(code, 1, err)
            self.assertTrue(submit.call_args.kwargs["resume"])
            other_rec = json.loads(other.read_text())
            for cid, entry in rec["samples"].items():
                next_entry = other_rec["samples"][cid]
                self.assertNotEqual(entry["file"], next_entry["file"])
                self.assertEqual(entry["sha256"], RUNNER.sha256(tmp / entry["file"]))
                self.assertEqual(next_entry["sha256"], RUNNER.sha256(tmp / next_entry["file"]))
            self.assertNotEqual(rec["samples"][ANCHOR_IDS[0]]["sha256"],
                                other_rec["samples"][ANCHOR_IDS[0]]["sha256"])
            code, _, _, submit = self.run_anchors(tmp, second, "--resume")
            self.assertEqual(code, 2)
            submit.assert_not_called()

    def test_cached_limits_and_values_are_checked_again_on_record(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = pathlib.Path(td)
            self.run_anchors(tmp, self.anchor_report())
            part = self.partial_path(tmp)
            saved = json.loads(part.read_text())
            for fault in ("rollup", "grade"):
                with self.subTest(fault=fault):
                    edited = json.loads(json.dumps(saved))
                    if fault == "rollup":
                        next(m for m in edited["measurement_rollup"]
                             if m["name"] == "o1_swing_pp")["limits"]["max"] = 4.0
                    else:
                        corner = edited["corners"][ANCHOR_IDS[0]]
                        corner["measurement_status"]["o1_swing_pp"] = "pass"
                        corner["status"] = "pass"
                    part.write_text(json.dumps(edited))
                    code, out, err, submit = self.run_anchors(tmp, None, name="record-b.json")
                    self.assertEqual(code, 1)
                    self.assertIn("limits differ" if fault == "rollup" else "grade conflicts", err)
                    self.assertFalse(out.exists())
                    submit.assert_not_called()

    def test_lost_shard_is_not_cached_and_resume_ignores_incomplete_legacy_partial(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = pathlib.Path(td)
            incomplete = self.anchor_report()
            incomplete["environment"]["remote"] = {"fleet": [{"job_id": "ok"}, None]}
            dead = incomplete["corners"][-1]
            RUNNER.measurement_map(dead)["p_ana"]["value"] = None
            code, out, err, _ = self.run_anchors(tmp, incomplete)
            self.assertEqual(code, 1)
            self.assertIn("lost shard", err)
            self.assertFalse(out.exists())
            part = self.partial_path(tmp)
            self.assertFalse(part.exists())

            # A report of a failed unit can also have complete worker metadata.
            del incomplete["environment"]["remote"]
            code, out, err, _ = self.run_anchors(tmp, incomplete)
            self.assertEqual(code, 1)
            self.assertIn("missing scalar", err)
            self.assertFalse(part.exists())

            # Old runner versions could save that incomplete report.
            with mock.patch.object(RUNNER, "B", MK.LONG_IB10):
                corners, samples = RUNNER.extract(incomplete, rec_clocks=MK.LONG_IB10.REC_CLOCKS)
            part.write_text(json.dumps({**self.long_identity(), **self.identity(self.long_identity()),
                                        "pdk_sources_stamp": self.PIN["sources_stamp"],
                                        "measurement_rollup": incomplete["measurements"],
                                        "corners": corners, "samples": samples}))
            code, out, err, submit = self.run_anchors(tmp, self.anchor_report(), "--resume")
            self.assertEqual(code, 1, err)
            self.assertTrue(submit.call_args.kwargs["resume"])
            self.assertEqual(json.loads(out.read_text())["summary"]["corner_count"], 7)


if __name__ == "__main__":
    unittest.main()
