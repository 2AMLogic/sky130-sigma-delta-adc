"""Tests for the OTA swing bench. Run:
python3 -I -m unittest discover -s sim/ota-swing -p 'test_*.py'

No fleet, no ngspice, no klt: every corner set here is hand-built. What is
pinned:

- The extraction arithmetic the record depends on: the finite-gain inversion
  (a known OTA gain round-trips through a synthetic settled vod), the
  railed-output refusal, the compression-point interpolation (crossed and
  never-crossed curves), and the interpolation at the #257 recorded swings.
- The record-admission gates (issue #94's rule for this bench): a missing
  anchor, a same-count substitution of one, a segment with no measurement,
  and a segment still moving at the measurement instant each refuse the
  record.
- A completed run's partial, saved with `save_partial` and reloaded with
  `load_partial`, still covers the anchors and builds its record: the JSON
  round trip decodes the corner identities as lists, which the shared rule
  normalizes instead of raising on (issue #393).
- The small-signal reference gate: a per-anchor disagreement with
  sim/ota-gain's record larger than the tolerance refuses the record.
- The committed deck and request are exactly what make_request.py builds,
  the request is the DR-002 anchor set with the fleet capacity wait, and the
  #257 swing reference table covers all 7 anchors with a cited sha256.
"""
import json
import math
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
import runner_test_common as rtc                                    # noqa: E402
import settling_common as sc  # noqa: E402


RUNNER = rtc.load_runner("run_swing_under_test", HERE / "run_swing.py")
MK = sys.modules["make_request"]
SC = sys.modules["settling_common"]
REQUEST = json.loads((HERE / "request.json").read_text())

ANCHOR_KEYS = [RUNNER.anchor_key(a) for a in SC.ANCHOR_POINTS]


def segment(vod, rip=None, outp=None, outn=None, amp=0.2, direction=1):
    return {"amp_vpp": amp, "direction": direction, "vod": vod,
            "rip": vod if rip is None else rip,
            "outp": 0.9 + vod / 2 if outp is None else outp,
            "outn": 0.9 - vod / 2 if outn is None else outn}


def settled_segments(beta_scale=1.0, gain_db=56.6, rail_from=None):
    """A full two-cell segment table whose OTA gain is `gain_db` at every
    amplitude up to `rail_from` (Vpp), beyond which the output pins."""
    cells = {}
    for cell in sorted(MK.CELLS):
        beta = MK.beta(MK.CELLS[cell]["ci_pf"]) * beta_scale
        segs = {}
        for i, seg in enumerate(MK.SEGMENTS):
            pol = "u" if seg["direction"] > 0 else "d"
            target = seg["amp_vpp"] / 2.0
            if rail_from is not None and seg["amp_vpp"] > rail_from:
                vod = math.copysign(target - 0.05, seg["direction"])   # railed short
            else:
                a = 10 ** (gain_db / 20.0)
                vod = math.copysign(target * beta * a / (1 + beta * a), seg["direction"])
            segs[f"{i:02d}{pol}"] = segment(vod, amp=seg["amp_vpp"],
                                            direction=seg["direction"])
        cells[cell] = segs
    return cells


def corner(segments=None, status="pass", key=("tt", 1.8, 27)):
    return {"status": status, "corner_key": key, "runtime_s": 12.0,
            "vdda_v": key[1], "segments": segments or settled_segments(),
            "diagnostics": []}


def full_corners():
    return {f"c{i}": corner(key=k) for i, k in enumerate(ANCHOR_KEYS)}


refuses = rtc.call


class SegGain(unittest.TestCase):
    def test_known_gain_round_trips(self):
        beta = MK.beta(2.0)
        a = 10 ** (56.6 / 20.0)
        target = 0.1
        vod = target * beta * a / (1 + beta * a)
        got, _ = RUNNER.seg_gain(segment(vod, amp=0.2, direction=1), beta)
        self.assertAlmostEqual(20 * math.log10(got), 56.6, places=6)

    def test_negative_polarity_uses_absolute_values(self):
        beta = MK.beta(3.334)
        a = 500.0
        seg = segment(-0.1 * beta * a / (1 + beta * a), amp=0.2, direction=-1)
        got, _ = RUNNER.seg_gain(seg, beta)
        self.assertAlmostEqual(got, a, places=3)

    def test_railed_output_is_refused_as_unresolvable(self):
        beta = MK.beta(2.0)
        # output pinned essentially at the target: err/target below ERR_MIN_REL
        got, vod = RUNNER.seg_gain(segment(0.1 - 1e-9, amp=0.2), beta)
        self.assertIsNone(got)
        self.assertAlmostEqual(vod, 0.1 - 1e-9)

    def test_overshot_output_is_refused(self):
        got, _ = RUNNER.seg_gain(segment(0.11, amp=0.2), MK.beta(2.0))
        self.assertIsNone(got)


class Compression(unittest.TestCase):
    def make_curve(self, drops):
        """amps/dB curve from {amp_vpp: drop_db} with a flat small-signal ref."""
        amps = sorted({MK.SMALL_REF_VPP, *drops.keys()})
        gains = [-drops.get(a, 0.0) for a in amps]
        return amps, gains

    def test_flat_curve_has_no_compression_points(self):
        amps, gains = self.make_curve({})
        self.assertIsNone(RUNNER.compression_point(amps, gains, 1.0))
        self.assertIsNone(RUNNER.compression_point(amps, gains, 3.0))

    def test_crossing_is_interpolated_not_snapped(self):
        amps, gains = self.make_curve({2.2: 1.6, 2.4: 3.2})
        cp1 = RUNNER.compression_point(amps, gains, 1.0)
        # amps are [0.2, 2.2, 2.4]; 1 dB sits on the 0.2->2.2 span
        self.assertAlmostEqual(cp1, 0.2 + 2.0 * (1.0 / 1.6), places=9)
        cp3 = RUNNER.compression_point(amps, gains, 3.0)
        self.assertAlmostEqual(cp3, 2.2 + 0.2 * ((3.0 - 1.6) / 1.6), places=9)

    def test_first_crossing_wins_on_a_nonmonotone_curve(self):
        amps, gains = self.make_curve({1.0: 1.5, 1.2: 0.2, 1.4: 2.5})
        self.assertAlmostEqual(RUNNER.compression_point(amps, gains, 1.0),
                               0.2 + 0.8 * (1 / 1.5), places=9)

    def test_gain_at_recorded_swing_interpolates_and_extrapolation_refuses(self):
        amps = [0.2, 0.4, 0.6]
        gains = [56.0, 55.0, 54.0]
        self.assertAlmostEqual(RUNNER.gain_at(amps, gains, 0.5), 54.5, places=9)
        self.assertAlmostEqual(RUNNER.gain_at(amps, gains, 0.2), 56.0, places=9)
        self.assertIsNone(RUNNER.gain_at(amps, gains, 0.61))
        self.assertIsNone(RUNNER.gain_at(amps, gains, 0.1))


class DeriveCell(unittest.TestCase):
    def test_flat_gain_curve_derives_cleanly(self):
        d = RUNNER.derive_cell(settled_segments(), "a")
        self.assertAlmostEqual(d["small_signal_gain_db"], 56.6, places=4)
        self.assertAlmostEqual(d["compression"]["cp1_vpp"], None)
        self.assertEqual(len(d["gain_vs_swing"]), len(MK.SWEEP_VPP) + 1)
        self.assertLessEqual(d["compression"]["worst_drift_v"], 1e-12)

    def test_railed_tail_marks_compression_early(self):
        d = RUNNER.derive_cell(settled_segments(rail_from=2.2), "b")
        # beyond 2.2 Vpp the synthetic output pins 50 mV short: gain collapses
        self.assertLess(d["compression"]["cp3_vpp"], 2.4)
        self.assertIsNotNone(d["compression"]["cp3_vpp"])

    def test_compression_point_carries_single_ended_range(self):
        d = RUNNER.derive_cell(settled_segments(rail_from=2.2), "a")
        some = next(iter(d["at_compression_points"].values()))
        lo, hi = some["single_ended_range_v"]
        self.assertLess(lo, 0.9)
        self.assertGreater(hi, 0.9)

    def test_drifting_segment_is_reported(self):
        segs = settled_segments()
        s = segs["a"]["26u"]            # 2.8 Vpp, up (even index)
        s["rip"] = s["vod"] + 0.02
        d = RUNNER.derive_cell(segs, "a")
        self.assertGreater(d["compression"]["worst_drift_v"], 0.01)


class RecordGates(unittest.TestCase):
    def test_complete_run_passes_every_gate(self):
        corners = full_corners()
        self.assertTrue(RUNNER.anchors_complete(corners))
        self.assertTrue(RUNNER.segments_present(corners))
        self.assertTrue(RUNNER.segments_settled(corners))

    def test_missing_anchor_refuses(self):
        corners = full_corners()
        del corners["c3"]
        ok, err = refuses(RUNNER.anchors_complete, corners)
        self.assertFalse(ok)
        self.assertIn("REFUSE", err)
        self.assertIn("6 of 7", err)

    def test_unexpected_anchor_refuses(self):
        corners = full_corners()
        corners["c99"] = corner(key=("tt", 1.8, 125))       # not an anchor
        self.assertFalse(RUNNER.anchors_complete(corners))

    def test_same_count_substitution_refuses(self):
        # issue #393: 7 rows, one of them not an anchor -- coverage is
        # identities, not a row count
        corners = full_corners()
        corners["c0"]["corner_key"] = ("tt", 1.8, 125)
        ok, err = refuses(RUNNER.anchors_complete, corners)
        self.assertFalse(ok)
        self.assertIn("unexpected", err)
        self.assertIn("('tt', 1.8, 125)", err)
        self.assertIn("('tt', 1.8, 27)", err)

    def test_missing_segment_measurement_refuses(self):
        corners = full_corners()
        corners["c0"]["segments"]["a"]["04u"]["outn"] = None
        ok, err = refuses(RUNNER.segments_present, corners)
        self.assertFalse(ok)
        self.assertIn("missing a measurement", err)

    def test_short_segment_table_refuses(self):
        corners = full_corners()
        del corners["c1"]["segments"]["b"]["13d"]
        ok, err = refuses(RUNNER.segments_present, corners)
        self.assertFalse(ok)
        self.assertIn("segments", err)

    def test_drifting_segment_refuses(self):
        corners = full_corners()
        s = corners["c2"]["segments"]["a"]["26u"]
        s["rip"] = s["vod"] + 0.01
        ok, err = refuses(RUNNER.segments_settled, corners)
        self.assertFalse(ok)
        self.assertIn("still moving", err)
        self.assertIn("mV", err)
    def test_settled_below_the_limit_passes(self):
        corners = full_corners()
        for cid in corners:
            for cell in corners[cid]["segments"]:
                for name, s in corners[cid]["segments"][cell].items():
                    s["rip"] = s["vod"] + 1e-6
        self.assertTrue(RUNNER.segments_settled(corners))


class PartialRoundTrip(rtc.RunnerCase):
    """The documented --record workflow: a completed run is saved under
    .partials/ and recorded later without re-simulating. The JSON round trip
    decodes each corner_key tuple as a list, which used to raise TypeError in
    the coverage gate and silently missed every c0p3 swing lookup downstream
    (issue #393)."""

    RUNNER = RUNNER
    BENCH = HERE
    ARGV0 = "run_swing.py"

    def input_names(self):
        return MK.REQUEST, MK.DECK

    def patch_extra(self, stack):
        stack.enter_context(mock.patch.object(RUNNER, "SCRATCH", self.work))

    def setUp(self):
        super().setUp()
        reference = json.loads(RUNNER.GAIN_RECORD.read_text())["corners"]
        self.corners = {}
        for i, key in enumerate(ANCHOR_KEYS):
            process, vdda, temp = key
            gain_db = reference[f"{process}/{vdda:.3f}V/{temp:g}C"]["dc_gain_db"]
            self.corners[f"c{i}"] = corner(key=key, segments=settled_segments(gain_db=gain_db))
        self.expected_shas = sc.shas(self.here / MK.REQUEST, self.here / MK.DECK)
        self.partial_path = self.partials / "swing.json"

    def save_corners(self):
        saved = {"corners": self.corners,
                 "environment": {"engine_version": "ngspice-47"},
                 "provenance": {"klt_version": "klt-test"},
                 "batch_receipt": None,
                 **self.expected_shas}
        sc.save_partial(self.partial_path, saved)

    def test_round_tripped_keys_are_lists_and_still_cover_the_anchors(self):
        self.save_corners()
        loaded = sc.load_partial(self.partial_path, self.expected_shas)
        self.assertIsNotNone(loaded)
        for c in loaded["corners"].values():
            self.assertIsInstance(c["corner_key"], list)
        ok, err = refuses(RUNNER.anchors_complete, loaded["corners"])
        self.assertTrue(ok, err)

    def test_a_round_tripped_substitution_is_refused(self):
        for key in [("tt", 1.8, 125), ("tt", 1.8, 27.5), ("tt", 1.8004, 27)]:
            with self.subTest(key=key):
                self.corners["c0"] = corner(key=key)
                self.save_corners()
                rc, _, err = self.run_main(["--record"], submits={})
                self.assertEqual(rc, 1, err)
                self.assertIn(f"unexpected: [{key!r}]", err)
                self.assertEqual(self.calls, [])
                self.assertFalse((self.here / "record.json").exists())

    def test_the_record_builds_from_a_reloaded_partial(self):
        self.save_corners()
        rc, _, err = self.run_main(["--record"], submits={})
        self.assertEqual(self.calls, [])
        self.assertEqual(rc, 0, err)
        rec = json.loads((self.here / "record.json").read_text())
        self.assertTrue(rec["pass"])
        self.assertEqual(len(rec["corners"]), 7)
        for cid, c in rec["corners"].items():
            self.assertEqual(c["corner_key"], list(self.corners[cid]["corner_key"]))
        # the swing lookups keyed on the normalized tuple: every anchor found
        # its c0p3 reference swing (with the list form these were silently
        # None and every verdict read "inconclusive")
        per_cell = rec["summary"]["per_cell"]
        self.assertEqual(set(per_cell), {c["label"] for c in MK.CELLS.values()})
        for cell in per_cell.values():
            self.assertEqual(cell["per_anchor"].keys(), self.corners.keys())
            for row in cell["per_anchor"].values():
                self.assertIsNotNone(row["o1_ref_swing_vpp"])
                self.assertIsNotNone(row["o2_ref_swing_vpp"])
                self.assertIsNotNone(row["gain_at_o1_swing_db"])
                self.assertIsNotNone(row["gain_at_o2_swing_db"])


class GainReferenceGate(unittest.TestCase):
    def build_xcheck(self, corner_gain_db, record_gain_db=56.6):
        corners = full_corners()
        derived = {cid: {c: RUNNER.derive_cell(settled_segments(gain_db=corner_gain_db), c)
                         for c in sorted(MK.CELLS)}
                   for cid in corners}
        xc = RUNNER.gain_xcheck(corners, derived)
        for cell in xc:
            for cid in xc[cell]:
                xc[cell][cid]["ota_gain_record_db"] = record_gain_db
                xc[cell][cid]["delta_db"] = corner_gain_db - record_gain_db
        return corners, xc

    def test_matching_reference_passes(self):
        _, xc = self.build_xcheck(56.6)
        self.assertTrue(RUNNER.gain_reference_matches(xc))

    def test_disagreeing_reference_refuses(self):
        _, xc = self.build_xcheck(53.0)   # 3.6 dB off the record
        ok, err = refuses(RUNNER.gain_reference_matches, xc)
        self.assertFalse(ok)
        self.assertIn("sim/ota-gain", err)

    def test_missing_record_entry_refuses(self):
        # an empty xcheck means nothing was verified against the record
        ok, err = refuses(RUNNER.gain_reference_matches, {})
        self.assertFalse(ok)
        self.assertIn("REFUSE", err)

    def test_full_reference_compares_every_anchor_for_both_cells(self):
        corners = full_corners()
        derived = {cid: {c: RUNNER.derive_cell(settled_segments(), c)
                         for c in sorted(MK.CELLS)}
                   for cid in corners}
        xc = RUNNER.gain_xcheck(corners, derived)
        self.assertEqual(sorted(xc), ["a", "b"])
        for per in xc.values():
            self.assertEqual(len(per), len(ANCHOR_KEYS))
            for row in per.values():
                self.assertNotIn("missing_reference", row)
                self.assertIsNotNone(row["ota_gain_record_db"])

    def test_committed_comparison_column_reproduces(self):
        # the committed swing record's comparison column is exactly what
        # gain_xcheck yields from the record's own corners against the
        # committed ota-gain reference: the single computed-once comparison
        # changes no recorded value (issue #338)
        rec = json.loads((HERE / "record.json").read_text())
        corners = {cid: {"corner_key": tuple(c["corner_key"])}
                   for cid, c in rec["corners"].items()}
        derived = {cid: {cell: {"small_signal_gain_db":
                                c[cell]["small_signal_gain_db"]}
                         for cell in ("a", "b")}
                   for cid, c in rec["corners"].items()}
        self.assertEqual(RUNNER.gain_xcheck(corners, derived),
                         rec["comparison_column"]["per_anchor"])

    def test_reference_missing_one_corner_refuses_and_names_it(self):
        # issue #338's reproduction: the swing run keeps all seven corners,
        # the ota-gain reference loses exactly one -- admission must refuse
        # naming it, not silently compare the other six
        corners = full_corners()
        derived = {cid: {c: RUNNER.derive_cell(settled_segments(), c)
                         for c in sorted(MK.CELLS)}
                   for cid in corners}
        full = RUNNER.gain_xcheck(corners, derived)
        key = ANCHOR_KEYS[0]
        gid = f"{key[0]}/{key[1]:.3f}V/{key[2]:g}C"
        dropped_cid = next(cid for cid in corners
                           if corners[cid]["corner_key"] == key)
        rec = json.loads(RUNNER.GAIN_RECORD.read_text())
        self.assertIn(gid, rec["corners"])
        del rec["corners"][gid]
        with tempfile.TemporaryDirectory() as td:
            ref = pathlib.Path(td) / "gain_record.json"
            ref.write_text(json.dumps(rec))
            saved_record = RUNNER.GAIN_RECORD
            RUNNER.GAIN_RECORD = ref
            try:
                xc = RUNNER.gain_xcheck(corners, derived)
            finally:
                RUNNER.GAIN_RECORD = saved_record
        for cell, per in xc.items():
            self.assertEqual(len(per), len(ANCHOR_KEYS))
            self.assertIn("missing_reference", per[dropped_cid])
            self.assertEqual(per[dropped_cid]["missing_reference"], gid)
            for cid, row in per.items():
                if cid != dropped_cid:
                    self.assertEqual(row, full[cell][cid])
        ok, err = refuses(RUNNER.gain_reference_matches, xc)
        self.assertFalse(ok)
        self.assertIn("REFUSE", err)
        self.assertIn(gid, err)


class SwingReference(unittest.TestCase):
    def test_reference_table_covers_exactly_the_anchor_set(self):
        want = {RUNNER.anchor_key(a) for a in SC.ANCHOR_POINTS}
        self.assertEqual(set(RUNNER.C0P3_SWINGS.keys()), want)

    def test_reference_block_cites_the_record_hash(self):
        blk = RUNNER.swing_reference_block()
        self.assertEqual(blk["file_sha256"], RUNNER.C0P3_RECORD_SHA256)
        self.assertEqual(len(blk["per_anchor_vpp"]), len(SC.ANCHOR_POINTS))
        for v in blk["per_anchor_vpp"].values():
            self.assertGreater(v["o1_swing_pp"], 2.2)
            self.assertLess(v["o1_swing_pp"], 2.6)

    def test_recorded_swings_lie_inside_the_sweep_grid(self):
        # the bench must be able to interpolate at every recorded swing
        top = max(v["o1_swing_pp"] for v in RUNNER.C0P3_SWINGS.values())
        self.assertLessEqual(top, MK.SWEEP_VPP[-1])
        o2 = max(v["o2_swing_pp"] for v in RUNNER.C0P3_SWINGS.values())
        self.assertGreaterEqual(min(v["o2_swing_pp"] for v in RUNNER.C0P3_SWINGS.values()),
                                MK.SWEEP_VPP[0])
        self.assertLessEqual(o2, MK.SWEEP_VPP[-1])


class RequestShape(unittest.TestCase):
    def test_request_is_the_anchor_set_tran_on_the_batch_backend(self):
        self.assertEqual(REQUEST["backend"], "batch")
        self.assertEqual(REQUEST["analysis"]["kind"], "tran")
        units = REQUEST["corners"]["units"]
        self.assertEqual(len(units), 7)
        want = sorted((p, v, t) for p, v, t in SC.ANCHOR_POINTS)
        self.assertEqual(sorted((u["process"], u["supply_v"]["vdda"],
                                 u["temperature_c"]) for u in units), want)
        self.assertEqual(REQUEST["batch"]["capacity_wait_s"], sc.CAPACITY_WAIT_S)
        self.assertIn("measureprec", REQUEST["options"]["ngspice_init"][1])

    def test_committed_deck_and_request_match_the_builder(self):
        self.assertEqual((HERE / "ota_swing.cir").read_text(), MK.build_deck())
        self.assertEqual(json.loads((HERE / "request.json").read_text()),
                         MK.build_request())

    def test_committed_request_serializes_byte_identically(self):
        fresh = (json.dumps(MK.build_request(), indent=2) + "\n").encode()
        self.assertEqual((HERE / "request.json").read_bytes(), fresh)

    def test_shared_builder_option_and_batch_defaults_reach_the_request(self):
        real = MK.request

        def builder_with_extra_defaults(*args, **kw):
            r = real(*args, **kw)
            r["options"]["keep_artifacts"] = True
            r["batch"]["capacity_wait_s"] = 999
            r["batch"]["max_retries"] = 3
            return r

        with mock.patch.object(MK, "request", builder_with_extra_defaults):
            r = MK.build_request()
        self.assertTrue(r["options"]["keep_artifacts"])
        self.assertEqual(r["batch"]["capacity_wait_s"], 999)
        self.assertEqual(r["batch"]["max_retries"], 3)

    def test_amplitude_grid_is_small_signal_then_beyond_2_6_vpp(self):
        self.assertEqual(MK.AMPS_VPP[0], MK.SMALL_REF_VPP)
        self.assertLess(MK.AMPS_VPP[0], 0.3)
        self.assertGreater(MK.SWEEP_VPP[-1], 2.6)

    def test_every_segment_has_its_measurement_cards(self):
        names = {m["name"] for m in REQUEST["measurements"]}
        for i, seg in enumerate(MK.SEGMENTS):
            pol = "u" if seg["direction"] > 0 else "d"
            for cell in sorted(MK.CELLS):
                for kind in ("vod", "outp", "outn", "rip"):
                    self.assertIn(MK.seg_name(cell, i, pol, kind), names)
        self.assertEqual(len(names), 1 + len(MK.SEGMENTS) * len(MK.CELLS) * 4)

    def test_small_signal_cards_carry_a_loop_closed_limit(self):
        by_name = {m["name"]: m for m in REQUEST["measurements"]}
        self.assertIn("limits", by_name[MK.seg_name("a", 0, "u", "vod")])
        self.assertIn("limits", by_name[MK.seg_name("b", 1, "d", "vod")])

    def test_segment_times_do_not_overlap_and_end_inside_t_end(self):
        prev_end = MK.T_PRE
        for seg in MK.SEGMENTS:
            self.assertGreaterEqual(seg["reset_start"], prev_end)
            self.assertGreater(seg["measure_t"], seg["steps"][-1])
            self.assertGreater(seg["end_t"], seg["measure_t"])
            self.assertLess(seg["ripple_t"], seg["measure_t"])
            prev_end = seg["end_t"]
        self.assertLessEqual(prev_end, MK.T_END + 1e-15)

    def test_each_cell_sees_its_own_bias_source(self):
        deck = (HERE / "ota_swing.cir").read_text()
        for c in sorted(MK.CELLS):
            self.assertIn(f"Ibias{c} vdda ibias{c} 5u", deck)
        self.assertNotIn("Ibias vdda ibias 5u", deck)


if __name__ == "__main__":
    unittest.main()
