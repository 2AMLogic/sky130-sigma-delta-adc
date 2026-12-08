"""Tests for behavioural model B. Run:
python3 -I -m unittest discover -s sim/bmodel -p 'test_*.py'

Tests use a short record (N = 2^13 output samples = 524 288 clocks) for speed;
run.py's ideal run uses 2^16. SNDR is a power ratio over [0, BW], so the short
record changes the bin width, not the expected value.
"""
import contextlib
import hashlib
import io
import json
import pathlib
import runpy
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

import numpy as np

import ceiling_gap
import model
import make_item5_envelope
import run
import sndr
import xcheck

HERE = pathlib.Path(__file__).resolve().parent
REPO = run.REPO
N = 2**13
OSR = 128


def ideal():
    return model.load_params(HERE / "ideal.json")


def sndr_at(params, amp_dbfs):
    return run.run_point(params, amp_dbfs, N, sndr.odd_cycles(N))[0]


# The eight parameter names a fixture corner declares under no_t_source.
# They stay spelled out here -- never derived from model.PARAM_DEFAULTS --
# so the fixtures remain an independent check of the corner schema: a
# parameter the model adds or renames fails these suites first.
NO_T_SOURCE_PARAMS = ("dc_gain", "settling_error", "ci_offset", "ci_gain_error",
                      "ktc_noise_var", "comparator_offset",
                      "comparator_hysteresis", "jitter_rms_s")


def fixture_corner(params=None):
    """Synthetic corner document: every NO_T_SOURCE_PARAMS parameter is
    declared fixture-sourced, so the corner loads with no committed T
    record (run.load_corner)."""
    return {
        "schema": "fixture",
        "corner_id": "tt/1.800V/27C",
        "sample_slug": "zz-fixture-no-such-samples",
        "params": dict(model.PARAM_DEFAULTS) if params is None else dict(params),
        "sources": {},
        "no_t_source": {k: {"why": "fixture"} for k in NO_T_SOURCE_PARAMS},
    }


def write_corner(tmp, params=None):
    path = tmp / "corner.json"
    path.write_text(json.dumps(fixture_corner(params)))
    return path


def t_side(params, n_clocks, tone_cycles, with_input=False):
    """T-format record from model B: a -6 dBFS coherent tone and integrator
    states rounded to seven places in volts; the long fixture also carries
    the input waveform in u_diff_v."""
    u = model.tone_input(10 ** (-6 / 20), tone_cycles, n_clocks, 1, 0, params)
    y, x1, x2 = model.modulate_with_states(u, params)
    rec = {
        "n_clocks": n_clocks,
        "y": [int(v) for v in y],
        "o1d_v": [round(float(v) * 1.2, 7) for v in x1],
        "o2d_v": [round(float(v) * 1.2, 7) for v in x2],
    }
    if with_input:
        rec["u_diff_v"] = [float(v) * 1.2 for v in u]
    return rec


def b_side(params, n_clocks, tone_cycles):
    """B-format side of the same run: the bitstream plus the states
    converted back to full scale."""
    s = t_side(params, n_clocks, tone_cycles)
    return {"y": s["y"],
            "x1_fs": [v / 1.2 for v in s["o1d_v"]],
            "x2_fs": [v / 1.2 for v in s["o2d_v"]],
            # made by the current model, as run.py --xcheck stamps it
            "code_sha256": run.code_state()["code_sha256"]}


def write_pair(tmp, b_params, t_params, n_clocks, tone_cycles,
               with_input=False, corner_params=None):
    """Write the corner, T-side and B-side fixture files; return their
    paths (corner, b, t)."""
    corner = write_corner(tmp, params=corner_params)
    t_path = tmp / "t.json"
    t_path.write_text(json.dumps(t_side(t_params, n_clocks, tone_cycles, with_input)))
    b_path = tmp / "b.json"
    b_path.write_text(json.dumps(b_side(b_params, n_clocks, tone_cycles)))
    return corner, b_path, t_path


class KnownSnrEstimator(unittest.TestCase):
    """`sndr_db` on a synthetic tone + white noise of known in-band SNR.

    This is the check that would have caught issue #107: `sndr_db` multiplied
    the lobe-summed signal-to-noise ratio by the window's ENBW, adding
    10*log10(2.004) = 3.02 dB to every figure. No modulator and no decimator
    are involved -- the record is built analytically, so the expected answer is
    known in closed form.

    The noise is white over the full output band [0, fout/2] = [0, 40 kHz] and
    SNDR is measured over [0, 20 kHz], so half the noise power is in band:
    in-band SNR = (A^2/2) / (sigma^2/2).
    """

    TOL_DB = 0.3

    def _case(self, n, amp, sigma, seed=0):
        cycles = sndr.odd_cycles(n)
        rng = np.random.default_rng(seed)
        rec = amp * np.sin(2 * np.pi * cycles * np.arange(n) / n) + sigma * rng.standard_normal(n)
        true_db = 10 * np.log10((amp * amp / 2) / (sigma * sigma * 0.5))
        got_db, det = sndr.sndr_db(rec, cycles)
        return true_db, got_db, det

    def test_matches_known_snr_at_2_13(self):
        true_db, got_db, _ = self._case(2**13, 0.5, 1e-3)
        self.assertAlmostEqual(got_db, true_db, delta=self.TOL_DB,
                               msg=f"estimator {got_db:.3f} dB vs true in-band SNR {true_db:.3f} dB")

    def test_matches_known_snr_at_2_16(self):
        true_db, got_db, _ = self._case(2**16, 0.5, 1e-3)
        self.assertAlmostEqual(got_db, true_db, delta=self.TOL_DB,
                               msg=f"estimator {got_db:.3f} dB vs true in-band SNR {true_db:.3f} dB")

    def test_matches_known_snr_at_lower_amplitude(self):
        true_db, got_db, _ = self._case(2**16, 0.25, 1e-3)
        self.assertAlmostEqual(got_db, true_db, delta=self.TOL_DB,
                               msg=f"estimator {got_db:.3f} dB vs true in-band SNR {true_db:.3f} dB")

    def test_enbw_factor_is_not_applied(self):
        """Regression guard: re-introducing `* enbw` must break the tolerance.

        Asserts both halves of issue #107 -- that the reported value agrees with
        truth, and that the ENBW-multiplied value does not. Without the second
        half, widening TOL_DB to 3.1 dB would quietly re-admit the bug.
        """
        true_db, got_db, det = self._case(2**16, 0.5, 1e-3)
        enbw_db = 10 * np.log10(det["enbw_bins"])
        self.assertAlmostEqual(enbw_db, 3.02, delta=0.05, msg="4-term Blackman-Harris ENBW")
        self.assertLess(abs(got_db - true_db), self.TOL_DB)
        self.assertGreater(abs(got_db + enbw_db - true_db), self.TOL_DB,
                           "an ENBW-corrected lobe sum must NOT pass this test (issue #107)")


class AnalysedWindow(unittest.TestCase):
    """The FFT analyses exactly the requested record (issue #114).

    `sndr.sinc3_decimate` returns two output samples fewer than its input
    holds periods for: the kernel is ``3*DECIM - 2`` clocks long. Until #114
    `run.run_point` sliced ``out[8 : 8 + n_out]`` out of that shorter stream
    and handed the estimator ``n_out - 2`` samples while the record said
    ``n_out``, so the tone was not coherent in the window it measured (1638.95
    cycles for 1639 at N = 2^16, 1.220740 Hz/bin for 1.220703). The runner now
    generates ``run.FILTER_TAIL_OUT`` more output periods of the same tone
    and refuses a short window instead of measuring it.
    """

    EVIDENCE_N = 2**16

    def test_estimator_receives_exactly_the_requested_samples(self):
        n = 2**13
        seen = []
        real = sndr.sndr_db

        def spy(rec, cycles, *args, **kwargs):
            seen.append(len(rec))
            return real(rec, cycles, *args, **kwargs)

        with mock.patch.object(run.sndr, "sndr_db", side_effect=spy):
            _val, det = run.run_point(ideal(), -6, n, sndr.odd_cycles(n))
        self.assertEqual(seen, [n])
        self.assertEqual(det["analysed_samples"], n)
        self.assertEqual(det["bin_bw_hz"], sndr.FOUT_HZ / n)

    def test_removing_the_filter_tail_is_an_error(self):
        """The defect itself: with no tail the stream is two outputs short, and
        the runner must raise rather than measure ``n - 2`` samples."""
        n = 2**13
        with mock.patch.object(run, "FILTER_TAIL_OUT", 0):
            with self.assertRaisesRegex(ValueError, "8190 analysed output samples, 8192 requested"):
                run.run_point(ideal(), -6, n, sndr.odd_cycles(n))

    def test_guard_reads_the_stream_length_not_the_tail_constant(self):
        """A decimator that starts returning one output fewer -- a longer kernel,
        another truncation -- is caught by the same check."""
        n = 2**13
        clocks = (n + run.WARMUP_OUT + run.FILTER_TAIL_OUT) * sndr.DECIM
        self.assertEqual(len(run.settled_record(np.ones(clocks), n)), n)
        real = sndr.sinc3_decimate
        with mock.patch.object(run.sndr, "sinc3_decimate", side_effect=lambda y: real(y)[:-1]):
            with self.assertRaisesRegex(ValueError, "8191 analysed output samples, 8192 requested"):
                run.settled_record(np.ones(clocks), n)

    def test_evidence_size_window_is_exactly_one_coherent_record(self):
        """At the evidence length: 65,536 samples, 1,639 cycles, 1.220703125 Hz/bin."""
        n = self.EVIDENCE_N
        cycles = sndr.odd_cycles(n)
        val, det = run.run_point(ideal(), -6, n, cycles)
        self.assertEqual(cycles, 1639)
        self.assertEqual(det["analysed_samples"], 65536)
        self.assertEqual(det["bin_bw_hz"], 1.220703125)
        self.assertEqual(cycles * det["analysed_samples"] / n, cycles)
        self.assertAlmostEqual(val, 83.387, delta=0.001)  # C1 = C2 = 0.3 (DR-013); 86.263 at 0.5/0.5

    def test_tail_continues_the_tone_at_the_same_frequency_and_phase(self):
        amp, n, decim, warm = 10 ** (-6 / 20), 2**13, sndr.DECIM, run.WARMUP_OUT
        cycles = sndr.odd_cycles(n)
        base = model.tone_input(amp, cycles, n, decim, warm, ideal())
        ext = model.tone_input(amp, cycles, n, decim, warm, ideal(), tail_out=run.FILTER_TAIL_OUT)
        self.assertEqual(len(base), (n + warm) * decim)
        self.assertEqual(len(ext), (n + warm + run.FILTER_TAIL_OUT) * decim)
        np.testing.assert_array_equal(ext[: len(base)], base)
        tail = np.arange(n * decim, n * decim + run.FILTER_TAIL_OUT * decim, dtype=np.float64)
        np.testing.assert_array_equal(ext[len(base):],
                                      amp * np.sin(2 * np.pi * cycles * tail / (n * decim)))

    def test_jitter_perturbs_the_whole_input_including_the_tail(self):
        """The tail is drawn from the tone's own sample instants, not appended
        jitter-free, so a nonideal run applies its jitter to every clock."""
        n, decim, warm = 2**13, sndr.DECIM, run.WARMUP_OUT
        cycles = sndr.odd_cycles(n)
        p = dict(ideal(), jitter_rms_s=1e-6)
        head = (n + warm) * decim
        clean = model.tone_input(1.0, cycles, n, decim, warm, ideal(), tail_out=run.FILTER_TAIL_OUT)
        jit = model.tone_input(1.0, cycles, n, decim, warm, p,
                               rng=np.random.default_rng(p["seed"]), tail_out=run.FILTER_TAIL_OUT)
        short = model.tone_input(1.0, cycles, n, decim, warm, p,
                                 rng=np.random.default_rng(p["seed"]))
        self.assertEqual(len(jit), head + run.FILTER_TAIL_OUT * decim)
        np.testing.assert_array_equal(jit[: len(short)], short)
        self.assertFalse(np.array_equal(jit[:head], clean[:head]))
        self.assertFalse(np.array_equal(jit[head:], clean[head:]))

    def test_tail_count_is_validated(self):
        for bad in (-1, 1.5, True):
            with self.subTest(tail_out=bad), self.assertRaises(ValueError):
                model.tone_input(1.0, 3, 64, 1, 0, ideal(), tail_out=bad)

    # Full-window evidence at C1 = C2 = 0.3 (DR-013), plus the DR-011
    # 0.50/0.50 records for the comparison of window lengths.
    IDEAL_RECORD = "sim/bmodel/records/20261205T044651Z-f8b2fa44.json"
    GAP_RECORD = "sim/bmodel/records/20261207T235655Z-ceiling-gap-f8b2fa44.json"
    GAP_RECORD_C0P5 = "sim/bmodel/records/20261204T075821Z-ceiling-gap-f8b2fa44.json"
    SHORT_WINDOW_GAP_RECORD = "sim/bmodel/records/20261203T200537Z-ceiling-gap-f8b2fa44.json"

    @staticmethod
    def _load(rel):
        return json.loads((REPO / rel).read_text())

    def test_committed_evidence_is_one_number_with_the_runner(self):
        """The appended ideal run, the appended decomposition's primary sinc^3
        path and a fresh run agree at -6 dBFS, and each names the full window
        with the bin bandwidth derived from it."""
        run_rec, gap, short = (self._load(rel) for rel in
                               (self.IDEAL_RECORD, self.GAP_RECORD, self.SHORT_WINDOW_GAP_RECORD))
        for rec, analysed in ((run_rec, run_rec["analysed_samples"]),
                              (gap, gap["paths"]["sinc3"]["analysed_samples"])):
            self.assertEqual((rec["record_len"], analysed), (65536, 65536))
        self.assertEqual(run_rec["tone_cycles_in_analysed_window"], 1639)
        self.assertEqual(gap["paths"]["sinc3"]["tone_cycles_in_analysed_window"], 1639)
        self.assertEqual(run_rec["bin_bw_hz"], 80000 / 65536)
        self.assertEqual(gap["paths"]["sinc3"]["bin_bw_hz"], run_rec["bin_bw_hz"])
        at_m6 = next(r for r in run_rec["sweep"] if r["amplitude_dbfs"] == -6)
        self.assertEqual((run_rec["amplitude_dbfs"], run_rec["peak_sndr_db"]), (-6, at_m6["sndr_db"]))
        self.assertEqual(gap["paths"]["sinc3"]["sndr_db"], at_m6["sndr_db"])
        self.assertIsNone(gap["cross_checks"]["effective_quantizer"]["gain_for_unscaled_ntf"])
        live, _det = run.run_point(ideal(), -6, 65536, sndr.odd_cycles(65536))
        self.assertAlmostEqual(live, at_m6["sndr_db"], places=9)

    def test_short_window_record_is_the_same_stream_two_samples_shorter(self):
        """The superseded decomposition read 65,534 samples of the same
        bitstream; the full window moves the sinc^3 figure by the delta the
        records state and leaves the brick-wall reading alone."""
        # Both records are the 0.50/0.50 loop: the comparison is of window length.
        gap, short = self._load(self.GAP_RECORD_C0P5), self._load(self.SHORT_WINDOW_GAP_RECORD)
        self.assertEqual(short["paths"]["sinc3"]["analysed_samples"], 65534)
        self.assertEqual(short["paths"]["brick_wall"]["sndr_db"], gap["paths"]["brick_wall"]["sndr_db"])
        self.assertAlmostEqual(gap["paths"]["sinc3"]["sndr_db"] - short["paths"]["sinc3"]["sndr_db"],
                               0.092488, places=5)
        self.assertAlmostEqual(short["deficit_db"] - gap["deficit_db"], 0.092488, places=5)

    def test_settling_threshold_evidence_is_on_the_full_window(self):
        """The re-recorded settling threshold and its two bracket records
        (sim/integrator-settling/bmodel_threshold.py --records)."""
        thr = json.loads((REPO / "sim/integrator-settling/bmodel-threshold-half-scale.json").read_text())
        self.assertEqual((thr["record_len"], thr["analysed_samples"]), (65536, 65536))
        self.assertEqual(thr["bin_bw_hz"], 80000 / 65536)
        by_se = {r["settling_error"]: r["peak_sndr_db"] for r in thr["scan"]}
        self.assertGreaterEqual(thr["threshold_peak_sndr_db"], thr["target_sndr_db"])
        self.assertLess(by_se[thr["first_failing_settling_error"]], thr["target_sndr_db"])
        self.assertEqual(10 ** (max(thr["amplitudes_dbfs"]) / 20), 0.5)
        self.assertAlmostEqual(thr["first_failing_settling_error"] - thr["threshold_settling_error"],
                               thr["resolution"])
        for side, se in (("passing", thr["threshold_settling_error"]),
                         ("failing", thr["first_failing_settling_error"])):
            with self.subTest(side=side):
                rec = self._load(thr["bracket_records"][side])
                self.assertEqual(rec["params"], dict(ideal(), settling_error=se))
                self.assertNotIn("T-extracted", rec["result_kind"])
                self.assertIsNone(rec.get("corner_params_file"))
                self.assertEqual([r["amplitude_dbfs"] for r in rec["sweep"]], thr["amplitudes_dbfs"])
                self.assertEqual(rec["peak_at_sweep_ceiling"],
                                 rec["amplitude_dbfs"] == max(thr["amplitudes_dbfs"]))
                self.assertEqual(rec["analysed_samples"], thr["record_len"])
                self.assertEqual(rec["bin_bw_hz"], 80000 / 65536)
                self.assertEqual(rec["peak_sndr_db"], by_se[se])

    def test_threshold_reruns_protect_existing_evidence(self):
        script = REPO / "sim/integrator-settling/bmodel_threshold.py"
        with tempfile.TemporaryDirectory() as td:
            target = pathlib.Path(td) / "summary.json"
            target.write_bytes(b"original evidence")
            for args in ([], ["--record-len", "2048", "--records"]):
                with self.subTest(args=args):
                    result = subprocess.run([sys.executable, "-I", str(script), "--out", str(target), *args],
                                            capture_output=True, text=True)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn("refusing to overwrite", result.stderr)
                    self.assertEqual(target.read_bytes(), b"original evidence")


class IdealVsFormula(unittest.TestCase):
    """The ideal model's SNDR against the *corrected* section 5.1 ceiling.

    Issue #108 / DR-007. Section 5.1 used to write the quantizer term as
    `6.02*N + 1.76`, which assumes a full-scale sine half a step beyond the
    outermost quantizer level. For a single-bit quantizer whose feedback is
    +/-1 that is 6.02 dB too high, and the section reported 94.2 dB at
    -6 dBFS where the level-count form gives 88.2 dB. The remaining gap to
    ideal model B is measured and split by `ceiling_gap.py`:

        spec 5.1 as written       94.25 dB  (closed form, superseded)
        level-count corrected     88.23 dB  (closed form)
        brick-wall bitstream      85.02 dB  (simulated) -> single-bit loop
        committed sinc^3 path     86.26 dB  (simulated) -> decimator, +ve

    Those are the 0.50/0.50 loop. At C1 = C2 = 0.3 (DR-013) the same chain
    reads 88.23 / 82.02 / 83.39 dB: single-bit loop 6.21 dB, decimator -1.37 dB.

    So the deficit is NOT the decimator and NOT the Boser-Wooley coefficients
    as such -- the sinc^3 path reads *higher* than a brick wall, because its
    passband droop attenuates more shaped noise than its finite stopband
    aliases back in. These tests assert that explained relationship. Widening
    a tolerance here hides a regression; the figures are pinned to the
    committed record, not chosen.
    """

    # Committed decomposition record, N = 2^16 (ceiling_gap.py), on the
    # full-length window of issue #114. The tests below run at N = 2^13 for
    # speed.
    # Re-measured at C1 = C2 = 0.3 (DR-013); 85.02 / 86.26 dB and terms
    # 3.20 / -1.24 dB at the superseded 0.50/0.50 loop (DR-007, DR-011).
    CORRECTED_BOUND_DB = 88.23
    BRICK_WALL_DB = 82.02
    SINC3_DB = 83.39
    TERMS_DB = {"formula_full_scale_convention": 6.02,
                "single_bit_loop": 6.21,
                "sinc3_decimator": -1.37}

    # Tolerance against those N = 2^16 figures. At 0.50/0.50 the spread of the measured
    # terms between N = 2^13 and N = 2^16 was 0.09 dB (decimator) and 0.01 dB
    # (single-bit loop); 0.2 dB covers it with margin and is the same figure
    # the record's own record-length check uses. Not chosen to pass.
    TOL_DB = 0.2
    EVIDENCE_N = 2**16

    def test_quantizer_term_convention_costs_6_02_db_at_one_bit(self):
        """The correction is exactly 20*log10(2^N/(2^N - 1)), and only bites at N = 1."""
        as_written = ceiling_gap.quantizer_term_db(1, level_count=False)
        corrected = ceiling_gap.quantizer_term_db(1, level_count=True)
        self.assertAlmostEqual(as_written, 7.78, delta=0.01)   # 6.02*1 + 1.76
        self.assertAlmostEqual(corrected, 1.76, delta=0.01)    # 10*log10(1.5)
        self.assertAlmostEqual(as_written - corrected, 6.02, delta=0.01)
        for n_bits in (13, 16):
            self.assertAlmostEqual(
                ceiling_gap.quantizer_term_db(n_bits, level_count=False),
                ceiling_gap.quantizer_term_db(n_bits, level_count=True), delta=0.002,
                msg=f"at N = {n_bits} the two conventions must agree: spec 5.5 is unaffected")

    def test_corrected_section_5_1_table(self):
        """Spec 5.1 as corrected: 79.2 / 94.2 / 109.3 dB full scale, 88.2 dB at -6 dBFS."""
        for osr, full_scale in ((64, 79.2), (128, 94.2), (256, 109.3)):
            self.assertAlmostEqual(ceiling_gap.bound_db(0, osr=osr), full_scale, delta=0.05)
        self.assertAlmostEqual(ceiling_gap.bound_db(-6, osr=OSR),
                               self.CORRECTED_BOUND_DB, delta=0.01)
        # The superseded form, kept only to pin the size of the correction:
        # 94.2 dB is now the FULL-SCALE ceiling, not the -6 dBFS one.
        self.assertAlmostEqual(ceiling_gap.bound_db(-6, osr=OSR, level_count=False),
                               94.25, delta=0.01)

    def test_closed_form_is_not_the_small_angle_approximation(self):
        """Rules out the formula's small-angle noise integral as a contributor."""
        self.assertAlmostEqual(ceiling_gap.exact_ntf_bound_db(-6, osr=OSR),
                               ceiling_gap.bound_db(-6, osr=OSR), delta=0.01)

    def test_ideal_b_sits_below_the_corrected_bound_by_the_explained_terms(self):
        """The model's own figure, against the corrected bound, is fully accounted for."""
        # At the committed record length: at C1 = C2 = 0.3 the N = 2^13 reading
        # is 0.42 dB below the N = 2^16 one, outside TOL_DB, so these two tests
        # run at 2^16 rather than widening the tolerance (DR-013).
        measured = run.run_point(ideal(), -6, self.EVIDENCE_N, sndr.odd_cycles(self.EVIDENCE_N))[0]
        bound = ceiling_gap.bound_db(-6, osr=OSR)
        self.assertLess(measured, bound,
                        "the ideal model is not expected to beat the corrected ceiling")
        explained = self.TERMS_DB["single_bit_loop"] + self.TERMS_DB["sinc3_decimator"]
        self.assertAlmostEqual(
            bound - measured, explained, delta=self.TOL_DB,
            msg=(f"ideal B reads {measured:.2f} dB against the corrected section 5.1 "
                 f"bound of {bound:.2f} dB: {bound - measured:.2f} dB, explained as "
                 f"{explained:.2f} dB (single-bit loop {self.TERMS_DB['single_bit_loop']} dB "
                 f"+ sinc^3 decimator {self.TERMS_DB['sinc3_decimator']} dB) by DR-007. "
                 f"A change here is either new work on the decomposition -- rerun "
                 f"ceiling_gap.py, commit the record, update these constants and "
                 f"DR-007 -- or a regression. Do not widen TOL_DB."))

    def test_decomposition_terms_reproduce(self):
        """Each of DR-007's three terms, re-measured, against the committed record."""
        d = ceiling_gap.decompose(ideal(), self.EVIDENCE_N)  # 2^16, see above
        self.assertAlmostEqual(d["paths"]["brick_wall"]["sndr_db"],
                               self.BRICK_WALL_DB, delta=self.TOL_DB)
        self.assertAlmostEqual(d["paths"]["sinc3"]["sndr_db"],
                               self.SINC3_DB, delta=self.TOL_DB)
        for name, expect in self.TERMS_DB.items():
            self.assertAlmostEqual(d["terms_db"][name], expect, delta=self.TOL_DB, msg=name)
        self.assertAlmostEqual(d["closure_db"], 0.0, delta=1e-9,
                               msg="the three terms are successive differences; "
                                   "closure is algebraic and must be exact")
        self.assertGreater(d["terms_db"]["sinc3_decimator"] * -1, 0.0,
                           "the sinc^3 path must read HIGHER than a brick wall: its "
                           "droop beats its aliasing (DR-007). A sign change here "
                           "revives the hypothesis #108 refuted.")

    def test_sinc3_path_is_exactly_run_pys_committed_path(self):
        """The decomposition must explain the *committed* figure, not a variant.

        `ceiling_gap.bitstream` and `ceiling_gap.sinc3_path` mirror
        `run.run_point` so they can reuse the one bitstream for both readings;
        if the two ever diverge, the decomposition stops being about the
        number `run.py` records.
        """
        cycles = sndr.odd_cycles(N)
        y, _u, skip, n_clk = ceiling_gap.bitstream(ideal(), -6, N, cycles)
        self.assertEqual(len(y), skip + n_clk + run.FILTER_TAIL_OUT * sndr.DECIM)
        self.assertEqual(ceiling_gap.sinc3_path(y, N, cycles)[0],
                         run.run_point(ideal(), -6, N, cycles)[0])

    def test_sinc3_figure_is_predicted_by_folding_the_full_rate_spectrum(self):
        """Independent cross-check: the decimator's own response explains its figure."""
        d = ceiling_gap.decompose(ideal(), N)
        self.assertAlmostEqual(d["cross_checks"]["sinc3_prediction_error_db"], 0.0,
                               delta=self.TOL_DB,
                               msg="folding the full-rate spectrum through the sinc^3 "
                                   "response must reproduce the measured sinc^3 figure")

    def test_full_window_and_predicted_alias_loss(self):
        """The sinc^3 path measures exactly the requested record (issue #114):
        `n_out` samples carrying an integer number of tone cycles at
        `fout / n_out` per bin, the same window as `run.run_point`."""
        d = ceiling_gap.decompose(ideal(), N)
        s3 = d["paths"]["sinc3"]
        self.assertEqual(s3["analysed_samples"], N)
        self.assertEqual(s3["tone_cycles_in_analysed_window"], sndr.odd_cycles(N))
        self.assertEqual(s3["bin_bw_hz"], sndr.FOUT_HZ / N)
        self.assertEqual(d["filter_tail_clocks"], run.FILTER_TAIL_OUT * sndr.DECIM)
        self.assertNotIn("sinc3_coherent", d["paths"])
        checks = d["cross_checks"]
        self.assertEqual(s3["sndr_db"], run.run_point(ideal(), -6, N, sndr.odd_cycles(N))[0])
        self.assertAlmostEqual(checks["predicted_alias_loss_db"],
                               checks["sinc3_droop_only_db"] - checks["sinc3_predicted_from_full_rate_db"])

    def test_nonideal_inputs_cannot_produce_an_ideal_record(self):
        with self.assertRaisesRegex(ValueError, "ideal parameters: settling_error"):
            ceiling_gap.decompose({**ideal(), "settling_error": 0.1}, N)

    def test_unresolvable_record_length_is_rejected_without_writing(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(SystemExit):
                ceiling_gap.main(["--params", str(pathlib.Path(__file__).parent / "ideal.json"),
                                  "--record-len", "32", "--out-dir", d])
            self.assertEqual(list(pathlib.Path(d).iterdir()), [])
        with self.assertRaisesRegex(ValueError, "cannot resolve"):
            ceiling_gap.decompose(ideal(), 32)

    def test_rescaled_loop_has_no_exact_gain_for_the_unscaled_ntf(self):
        d = ceiling_gap.decompose(ideal(), N)
        eq = d["cross_checks"]["effective_quantizer"]
        self.assertAlmostEqual(eq["gain"], 4.60, delta=0.05)
        self.assertAlmostEqual(eq["err_var"], 0.285, delta=0.005)
        # Cancelling the first delay fixes g uniquely. The second delay survives.
        c1, c2 = model.C1, model.C2
        g = 2 / c2
        self.assertEqual(c2 * g - 2, 0)
        self.assertAlmostEqual(1 - c2 * g + c1 * c2 * g, -0.4)
        self.assertIsNone(eq["gain_for_unscaled_ntf"])
        self.assertIn("no scalar gain", ceiling_gap.report(d))

    def test_historical_loop_gain_cancels_both_ntf_denominator_terms(self):
        with mock.patch.multiple(model, C1=0.5, C2=0.5):
            d = ceiling_gap.decompose(ideal(), N)
            g = d["cross_checks"]["effective_quantizer"]["gain_for_unscaled_ntf"]
            self.assertEqual(g, 4.0)
            self.assertEqual(model.C2 * g - 2, 0)
            self.assertEqual(1 - model.C2 * g + model.C1 * model.C2 * g, 0)
            self.assertEqual(ceiling_gap.exact_ntf_bound_db(gain=g),
                             ceiling_gap.exact_ntf_bound_db())
            self.assertIn("unscaled NTF would need 4.0", ceiling_gap.report(d))


class SettledDecimatorComparison(unittest.TestCase):
    def test_resolvable_windows_include_the_full_noise_band(self):
        for n in (2**13, 2**16):
            with self.subTest(n=n):
                edge = sndr.check_fft_geometry(n, sndr.odd_cycles(n))
                self.assertEqual(edge, n // 4)  # 20 kHz at 80 kSps

    def test_unresolvable_cli_windows_cannot_write_records(self):
        main = runpy.run_path(str(REPO / "verification/decimator/bmodel_xcheck.py"))["main"]
        with tempfile.TemporaryDirectory() as tmp:
            output = pathlib.Path(tmp)
            with mock.patch.dict(main.__globals__, HERE=output):
                for n in (128, 256):
                    with self.subTest(n=n), contextlib.redirect_stderr(io.StringIO()) as err:
                        with self.assertRaises(SystemExit) as failure:
                            main(["--row-11", "--record-len", str(n), "--record"])
                        self.assertEqual(failure.exception.code, 2)
                        self.assertIn(f"record length {n} cannot resolve", err.getvalue())
                        self.assertEqual(list(output.iterdir()), [])

    def test_half_scale_uses_same_settled_coherent_window(self):
        bench = runpy.run_path(str(REPO / "verification/decimator/bmodel_xcheck.py"))
        n = 1024
        cycles = sndr.odd_cycles(n)
        decim = sndr.DECIM
        coefs = bench["dm"].load_coefs()
        point, _ = bench["one_point"](ideal(), 20 * np.log10(0.5), n, cycles, coefs)

        # Independent replay: phase zero at word 8, discard 12 words per the
        # reset policy, then supply two more frames for the sinc³ convolution.
        clocks = np.arange(-8 * decim, (n + 6) * decim)
        tone = 0.5 * np.sin(2 * np.pi * cycles * clocks / (n * decim))
        bits = model.modulate(tone, ideal())
        sinc3 = sndr.sinc3_decimate(bits)
        rtl = bench["dm"].Decimator(coefs).run((bits > 0).astype(int).tolist())
        for path, outputs, field in (("sinc3", sinc3, "sndr_sinc3_db"),
                                     ("rtl", rtl, "sndr_rtl_model_db")):
            with self.subTest(path=path):
                expected, _ = sndr.sndr_db(np.asarray(outputs[12:12 + n]), cycles)
                self.assertEqual(point[f"{path}_analysed_samples"], n)
                self.assertEqual(point[f"{path}_bin_bw_hz"], sndr.FOUT_HZ / n)
                self.assertAlmostEqual(point[field], expected, places=9)
        self.assertAlmostEqual(point["input_referred_noise_plus_distortion_rtl_minus_sinc3_db"],
                               point["sndr_sinc3_db"] - point["sndr_rtl_model_db"])


class Monotone(unittest.TestCase):
    def test_lower_dc_gain_lowers_sndr(self):
        s = []
        for gain in (1000.0, 100.0, 20.0, 5.0):
            p = ideal()
            p["dc_gain"] = gain
            s.append(sndr_at(p, -6))
        self.assertTrue(all(a > b for a, b in zip(s, s[1:])), s)
        # A = 1000 leaks 0.1 % per clock: at this record length its SNDR is
        # indistinguishable from infinite gain (0.66 dB apart, in the
        # estimator's noise, at C1 = 0.3), so only a bounded gap is asserted.
        self.assertLess(abs(sndr_at(ideal(), -6) - s[0]), 1.0, s)

    def test_same_params_same_sndr(self):
        p = ideal()
        p["ktc_noise_var"] = 1e-8
        self.assertEqual(sndr_at(p, -6), sndr_at(p, -6))


class Params(unittest.TestCase):
    def test_unknown_key_rejected(self):
        p = ideal()
        p["bogus"] = 1
        with self.assertRaises(ValueError):
            model.validate_params(p)

    def test_missing_key_rejected(self):
        p = ideal()
        del p["seed"]
        with self.assertRaises(ValueError):
            model.validate_params(p)


class AppendOnly(unittest.TestCase):
    def test_second_write_fails_and_leaves_file_unchanged(self):
        with tempfile.TemporaryDirectory() as td:
            path = pathlib.Path(td) / "r.json"
            run.write_record(path, {"a": 1})
            before = path.read_bytes()
            with self.assertRaises(FileExistsError):
                run.write_record(path, {"a": 2})
            self.assertEqual(path.read_bytes(), before)


class RecordFields(unittest.TestCase):
    def test_record_carries_required_fields(self):
        p = ideal()
        table, best, det, cycles = run.sweep(p, 2**12, amplitudes=[-6])
        rec = run.build_record(p, "x", 2**12, table, best, det, cycles)
        json.dumps(rec)
        for k in ("source", "record_len", "analysed_samples", "window", "bin_bw_hz",
                  "amplitude_dbfs", "peak_sndr_db", "cross_check",
                  "tone_cycles_in_analysed_window", "filter_tail_clocks"):
            self.assertIn(k, rec)
        self.assertEqual(rec["source"], "B")
        self.assertEqual(rec["cross_check"], "none (ideal parameters)")
        self.assertTrue(rec["peak_at_sweep_ceiling"])
        self.assertEqual(rec["analysed_samples"], rec["record_len"])
        self.assertEqual(rec["tone_cycles_in_analysed_window"], rec["tone_cycles"])
        self.assertEqual(rec["bin_bw_hz"], sndr.FOUT_HZ / rec["analysed_samples"])
        self.assertEqual(rec["filter_tail_clocks"], run.FILTER_TAIL_OUT * sndr.DECIM)

    def test_parameter_source_controls_t_extraction_label(self):
        p = dict(ideal(), settling_error=0.49)
        sweep = run.sweep(p, 2048, amplitudes=[-7])
        rec = run.build_record(p, "x", 2048, *sweep)
        self.assertNotIn("T-extracted", rec["result_kind"])
        self.assertEqual(rec["corner"], "none (parameters not tied to a corner)")
        self.assertNotIn("corner_params_file", rec)
        corner = run.load_corner(HERE / "corners/tt-1.800V-27C.json")
        sweep = run.sweep(corner["params"], 2048, amplitudes=[-7])
        rec = run.build_record(corner["params"], "x", 2048, *sweep, corner=corner)
        self.assertIn("T-extracted", rec["result_kind"])
        self.assertEqual(rec["corner"], corner["corner_id"])
        self.assertEqual(rec["corner_params_file"]["sources"], corner["sources"])


class CornerParams(unittest.TestCase):
    """sim/bmodel/corners/<anchor>.json loading (run.load_corner).

    The corner file is the schema: every model-B parameter must be covered by
    a T source or listed under no_t_source, and every named T record must
    exist and hash to the sha256 the file names. A fixture corner declares
    all its parameters under no_t_source so no committed record is needed.
    """

    def write_and_load(self, doc, tmp):
        path = tmp / "corner.json"
        path.write_text(json.dumps(doc))
        return run.load_corner(path)

    def test_committed_corner_files_load(self):
        """Every committed corner file still validates against its named T
        records: a record edited after the corner file was written fails
        here instead of silently feeding stale parameters to a sweep."""
        corners = sorted((HERE / "corners").glob("*.json"))
        self.assertGreaterEqual(len(corners), 7)
        for c in corners:
            run.load_corner(c)

    def test_unknown_param_key_refused(self):
        with tempfile.TemporaryDirectory() as td:
            doc = fixture_corner()
            doc["params"]["bogus"] = 1
            with self.assertRaises(ValueError):
                self.write_and_load(doc, pathlib.Path(td))

    def test_missing_param_key_refused(self):
        with tempfile.TemporaryDirectory() as td:
            doc = fixture_corner()
            del doc["params"]["seed"]
            with self.assertRaises(ValueError):
                self.write_and_load(doc, pathlib.Path(td))

    def test_missing_wrapper_key_refused(self):
        with tempfile.TemporaryDirectory() as td:
            doc = fixture_corner()
            del doc["sources"]
            with self.assertRaises(ValueError):
                self.write_and_load(doc, pathlib.Path(td))

    def test_uncovered_parameter_refused(self):
        """A parameter with neither a T source nor a no_t_source entry is an
        error, never a silent default (issue #128 acceptance criteria)."""
        with tempfile.TemporaryDirectory() as td:
            doc = fixture_corner()
            del doc["no_t_source"]["ktc_noise_var"]
            with self.assertRaises(ValueError):
                self.write_and_load(doc, pathlib.Path(td))

    def test_missing_record_refused(self):
        with tempfile.TemporaryDirectory() as td:
            doc = fixture_corner()
            doc["sources"] = {"dc_gain": {
                "record": "sim/no-such-record.json",
                "record_sha256": "sha256:" + "0" * 64,
            }}
            with self.assertRaises(ValueError) as cm:
                self.write_and_load(doc, pathlib.Path(td))
            self.assertIn("does not exist", str(cm.exception))

    def test_stale_record_hash_refused(self):
        real = REPO / "sim/ota-gain/record.json"
        with tempfile.TemporaryDirectory() as td:
            doc = fixture_corner()
            doc["sources"] = {"dc_gain": {
                "record": "sim/ota-gain/record.json",
                "record_sha256": "sha256:" + "0" * 64,
            }}
            with self.assertRaises(ValueError) as cm:
                self.write_and_load(doc, pathlib.Path(td))
            self.assertIn("hashes to", str(cm.exception))
        self.assertTrue(real.is_file())  # the source the test pinned against


class CrossCheck(unittest.TestCase):
    """xcheck.compare_corner on fixture bitstream pairs.

    Both sides of every fixture come from model B itself -- these tests
    exercise the comparison arithmetic and its gates, not model quality: the
    real cross-check evidence is the committed xcheck-record.json built from
    the transistor-level samples (issue #125). The positive-control pair
    differs by a small comparator-offset perturbation; the negative control
    is a deliberately wrong parameter set and must fail.
    """

    N = 1024
    TONE_CYCLES = 3

    def compare(self, tmp, b_params, t_params):
        corner, b_path, t_path = write_pair(tmp, b_params, t_params,
                                            self.N, self.TONE_CYCLES)
        return xcheck.compare_corner(corner, b_path, t_path)

    def test_near_identical_pair_passes_all_legs(self):
        with tempfile.TemporaryDirectory() as td:
            p = dict(model.PARAM_DEFAULTS)
            q = dict(p, comparator_offset=p["comparator_offset"] + 1e-4)
            entry = self.compare(pathlib.Path(td), q, p)
            self.assertEqual(entry["legs_failed"], [], entry["legs"])
            self.assertTrue(all(v["pass"] for v in entry["legs"].values()))

    def test_wrong_parameter_set_fails(self):
        """Negative control: a deliberately wrong B parameter set must fail
        the cross-check, not slide through the gates."""
        with tempfile.TemporaryDirectory() as td:
            p = dict(model.PARAM_DEFAULTS)
            wrong = dict(p, dc_gain=2.0, ktc_noise_var=1e-3,
                         comparator_offset=0.2, comparator_hysteresis=0.2)
            entry = self.compare(pathlib.Path(td), wrong, p)
            self.assertNotEqual(entry["legs_failed"], [],
                                "the negative control must fail at least one leg")
            self.assertEqual(entry["legs_passed"], [], entry["legs"])

    def test_length_mismatch_refused(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = pathlib.Path(td)
            p = dict(model.PARAM_DEFAULTS)
            corner = write_corner(tmp)
            t_path = tmp / "t.json"
            t_path.write_text(json.dumps(t_side(p, self.N, self.TONE_CYCLES)))
            b = b_side(p, self.N, self.TONE_CYCLES)
            b["y"] = b["y"][:-1]
            b["x1_fs"] = b["x1_fs"][:-1]
            b["x2_fs"] = b["x2_fs"][:-1]
            b_path = tmp / "b.json"
            b_path.write_text(json.dumps(b))
            with self.assertRaises(ValueError):
                xcheck.compare_corner(corner, b_path, t_path)

    def test_passing_corner_is_still_incomplete(self):
        """A corner whose every computable leg passes is reported
        `incomplete`, never passed: DR-001's in-band SNDR leg is not
        computable at the committed T record length, so B numbers stay
        uncross-checked and out of row 2 (issue #128)."""
        with tempfile.TemporaryDirectory() as td:
            p = dict(model.PARAM_DEFAULTS)
            entry = xcheck.finalise_entry(
                self.compare(pathlib.Path(td), p, p))
            self.assertTrue(entry["cross_check_status"].startswith("incomplete"))
            self.assertIsNone(entry["sndr_inband_db"]["b"])
            self.assertFalse(entry["sndr_inband_db"]["computable"])

    def test_missing_t_bitstream_reported_uncrosschecked(self):
        """A corner with no committed T bitstream is reported
        uncross-checked, never skipped (issue #128 acceptance criteria)."""
        with tempfile.TemporaryDirectory() as td:
            entry = xcheck.finalise_entry(
                xcheck.no_t_samples_entry(write_corner(pathlib.Path(td))))
            self.assertTrue(entry["cross_check_status"].startswith("uncross-checked"))
            self.assertIsNotNone(entry["error"])
            self.assertIsNone(entry["t_samples_file"])


class CodeIdentity(unittest.TestCase):
    """`code_sha256` names the code that produced the number.

    `git_commit` + `git_dirty` cannot: a record is written before the commit
    that contains it, so the tree is dirty on every run and the stamped commit
    is only the base the run started from (issue #110). Two records with the
    same `params_sha256` and different estimators are indistinguishable by
    their git fields alone.
    """

    def test_build_record_stamps_bmodel_code_hashes(self):
        p = ideal()
        table, best, det, cycles = run.sweep(p, 2**12, amplitudes=[-6])
        rec = run.build_record(p, "x", 2**12, table, best, det, cycles)
        self.assertEqual(set(rec["code_sha256"]),
                         {"sim/bmodel/model.py", "sim/bmodel/sndr.py", "sim/bmodel/run.py"})
        for rel, got in rec["code_sha256"].items():
            want = hashlib.sha256((run.REPO / rel).read_bytes()).hexdigest()
            self.assertEqual(got, want, rel)

    def test_code_state_adds_extra_paths(self):
        extra = HERE / "test_bmodel.py"
        m = run.code_state(extra=[extra])["code_sha256"]
        self.assertEqual(set(m), {"sim/bmodel/model.py", "sim/bmodel/sndr.py",
                                  "sim/bmodel/run.py", "sim/bmodel/test_bmodel.py"})
        self.assertEqual(m["sim/bmodel/test_bmodel.py"],
                         hashlib.sha256(extra.read_bytes()).hexdigest())

    def test_hash_tracks_file_contents(self):
        """A one-byte edit moves only that entry."""
        base = run.code_state()["code_sha256"]
        with tempfile.TemporaryDirectory() as td:
            fake = pathlib.Path(td) / "sndr.py"
            fake.write_bytes((HERE / "sndr.py").read_bytes() + b"\n# one byte\n")
            self.assertNotEqual(hashlib.sha256(fake.read_bytes()).hexdigest(),
                                base["sim/bmodel/sndr.py"])
        self.assertEqual(run.code_state()["code_sha256"], base)

    def test_decompose_record_stamps_ceiling_gap_code_hash(self):
        """The ceiling-gap record names its own estimator, not just run.py's.

        `ceiling_gap.decompose()` is a second B-record writer, so it has to
        stamp `code_sha256` the same way `run.build_record` does (issue #108),
        and the map has to include `ceiling_gap.py` itself -- without the
        `extra=[__file__]` the record would name the three shared B-model files
        and silently omit the code that actually produced the decomposition.
        """
        d = ceiling_gap.decompose(ideal(), 2**12)
        self.assertEqual(set(d["code_sha256"]),
                         {"sim/bmodel/model.py", "sim/bmodel/sndr.py",
                          "sim/bmodel/run.py", "sim/bmodel/ceiling_gap.py"})
        for rel, got in d["code_sha256"].items():
            want = hashlib.sha256((run.REPO / rel).read_bytes()).hexdigest()
            self.assertEqual(got, want, rel)


class Item5EnvelopeRecords(unittest.TestCase):
    """`make_item5_envelope` binds every records[] field to the record its
    entry names, and the committed envelope agrees with the records on disk.

    The first revision of the generator built `records[]` with a
    comprehension that referenced a leaked outer name -- always the last
    RECORDS entry (fs/1.800V/27C) -- so all seven committed entries carried
    fs's corner_params_file, corner_params_sha256, peak SNDR and
    cross_check. Six corners' peak SNDR was attributed to the wrong corner,
    and the two ss corners' span_10pct failures ("a corner that fails is
    reported as failed", item #128's acceptance criteria) were replaced by
    fs's all-computable-legs string. The content-hash gate cannot catch
    this: it proves the envelope has not been edited since the manifest was
    written, not that the generator put the right corner's values in it.
    """

    @staticmethod
    def _committed_recs():
        return {cid: json.loads((REPO / rel).read_text())
                for cid, rel in make_item5_envelope.RECORDS.items()}

    @staticmethod
    def _assert_entry_matches_record(test, entry):
        rec = json.loads((REPO / entry["file"]).read_text())
        test.assertEqual(entry["corner_params_file"], rec["corner_params_file"]["path"])
        test.assertEqual(entry["corner_params_sha256"], rec["corner_params_file"]["sha256"])
        test.assertEqual(entry["peak_sndr_db_uncross_checked"], rec["peak_sndr_db"])
        test.assertEqual(entry["cross_check"], rec["cross_check"])

    def test_entry_fields_come_from_the_named_record(self):
        entries = make_item5_envelope.build_records(self._committed_recs())
        self.assertEqual([e["corner_id"] for e in entries],
                         list(make_item5_envelope.RECORDS))
        for entry in entries:
            self.assertEqual(entry["file"], make_item5_envelope.RECORDS[entry["corner_id"]])
            self._assert_entry_matches_record(self, entry)

    def test_ss_corners_carry_their_span_failure(self):
        entries = {e["corner_id"]: e
                   for e in make_item5_envelope.build_records(self._committed_recs())}
        for cid in ("ss/1.620V/125C", "ss/1.620V/-40C"):
            self.assertIn("FAILED legs: span_10pct", entries[cid]["cross_check"])
            self.assertNotEqual(entries[cid]["peak_sndr_db_uncross_checked"],
                                entries["fs/1.800V/27C"]["peak_sndr_db_uncross_checked"])

    def test_check_records_refuses_leaked_values(self):
        """The defect shape itself: `file` bound per corner, values leaked
        from the last RECORDS entry. The re-derivation guard must refuse."""
        entries = make_item5_envelope.build_records(self._committed_recs())
        leaked = entries[-1]
        for key in ("corner_params_file", "corner_params_sha256",
                    "peak_sndr_db_uncross_checked", "cross_check"):
            entries[0][key] = leaked[key]
        with self.assertRaises(SystemExit):
            make_item5_envelope.check_records(entries)

    def test_committed_envelope_matches_its_records(self):
        envelope = json.loads((HERE / "item5-model-run.json").read_text())
        self.assertEqual([e["corner_id"] for e in envelope["records"]],
                         list(make_item5_envelope.RECORDS))
        for entry in envelope["records"]:
            self._assert_entry_matches_record(self, entry)


class CrossCheckLong(unittest.TestCase):
    """compare_corner(long=True) at the corrigendum's 4096-clock record
    (DR-001 corrigendum 01, issue #290): DR-001 item 3's in-band SNDR leg is
    computable and applied, and the first record's in-band-power proxy is
    demoted to a reported diagnostic. Both fixture sides still come from
    model B itself -- these tests exercise the comparison arithmetic and its
    gates, not model quality; the real evidence is the committed
    xcheck-record-long-dc-excluded.json built from the long transistor-level
    samples (the first derivation, xcheck-record-long.json, summed bins
    1..edge without sec 1.2's DC-leakage exclusion and is superseded).

    The tone bin (12) is read from the long bench's committed record
    (record-long.json, input_sequence.tone_cycles_in_record), exactly as the
    short path reads the short record."""

    N = 4096
    TONE_CYCLES = 12

    def compare(self, tmp, b_params, t_params):
        # The corner file carries the B side's parameters, as the real
        # pipeline does (run.py --xcheck loads them from the corner file),
        # so the seed ensemble re-derives the committed B side exactly.
        corner, b_path, t_path = write_pair(tmp, b_params, t_params,
                                            self.N, self.TONE_CYCLES,
                                            with_input=True,
                                            corner_params=b_params)
        return xcheck.compare_corner(corner, b_path, t_path, long=True)

    def test_band_resolves_with_noise_bins_beside_the_lobe(self):
        """The BH-lobe-vs-band edge case at N_T: 1250 Hz bins put the 20 kHz
        band at bins 1..16, the coherent tone at exact bin 12, its lobe at
        8..16, and -- after sec 1.2's DC-leakage exclusion (bins 0..4,
        sndr.DC_EXCL_BINS) -- 3 in-band noise bins (5..7) beside it
        (issue #290)."""
        fs = run.model.FS_HZ
        _, edge = xcheck.band_bins(self.N, fs, sndr.BW_HZ)
        self.assertEqual(edge, 16)
        self.assertEqual(sndr.BW_HZ * self.N / fs, 16.0)
        lobe = xcheck.lobe_bins(12)
        self.assertEqual(int(lobe[0]), 8)
        self.assertEqual(int(lobe[-1]), 16)
        noise = xcheck.inband_noise_bin_indices(edge, 12)
        self.assertEqual([int(b) for b in noise], list(range(5, 8)))

    def test_band_does_not_resolve_at_1024(self):
        """The short record stays honestly incomputable: 5 kHz bins, band
        bins 1..4, tone lobe -1..7 covering all of them."""
        fs = run.model.FS_HZ
        _, edge = xcheck.band_bins(1024, fs, sndr.BW_HZ)
        self.assertEqual(edge, 4)
        self.assertEqual(len(xcheck.inband_noise_bin_indices(edge, 3)), 0)

    def test_near_identical_pair_passes_all_legs_including_sndr(self):
        with tempfile.TemporaryDirectory() as td:
            p = dict(model.PARAM_DEFAULTS)
            q = dict(p, comparator_offset=p["comparator_offset"] + 1e-4)
            entry = xcheck.finalise_entry(self.compare(pathlib.Path(td), q, p),
                                          long=True)
            self.assertEqual(entry["legs_failed"], [], entry["legs"])
            self.assertIn("sndr_inband_3db", entry["legs"])
            self.assertNotIn("inband_power_3db", entry["legs"],
                             "the proxy is demoted once the SNDR leg applies")
            self.assertTrue(entry["sndr_inband_db"]["computable"])
            self.assertLessEqual(entry["sndr_inband_db"]["delta_db"], 3.0)
            self.assertTrue(entry["cross_check_status"].startswith("passed"))
            self.assertIn("cross-checked", entry["cross_check_status"])

    def test_wrong_parameter_set_fails(self):
        """Negative control: a deliberately wrong B parameter set must fail
        the cross-check at the long length too, not slide through."""
        with tempfile.TemporaryDirectory() as td:
            p = dict(model.PARAM_DEFAULTS)
            wrong = dict(p, dc_gain=2.0, ktc_noise_var=1e-3,
                         comparator_offset=0.2, comparator_hysteresis=0.2)
            entry = xcheck.finalise_entry(self.compare(pathlib.Path(td), wrong, p),
                                          long=True)
            self.assertNotEqual(entry["legs_failed"], [],
                                "the negative control must fail at least one leg")
            self.assertTrue(entry["cross_check_status"].startswith("failed"))
            self.assertIn("model finding", entry["cross_check_status"])

    def test_length_mismatch_refused(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = pathlib.Path(td)
            p = dict(model.PARAM_DEFAULTS)
            corner = write_corner(tmp)
            t_path = tmp / "t.json"
            t_path.write_text(json.dumps(
                t_side(p, self.N, self.TONE_CYCLES, with_input=True)))
            b = b_side(p, self.N, self.TONE_CYCLES)
            b["y"] = b["y"][:-1]
            b_path = tmp / "b.json"
            b_path.write_text(json.dumps(b))
            with self.assertRaises(ValueError):
                xcheck.compare_corner(corner, b_path, t_path, long=True)

    def test_seed_ensemble_verdict_branches(self):
        """The ensemble rule itself (issue #290 review round 3): the gate
        returns a verdict only where its outcome is invariant across the
        model's noise seeds -- all-out is a robust fail, all-in a robust
        pass, a straddling ensemble is indeterminate."""
        self.assertEqual(xcheck.ensemble_verdict([-8.0, -6.1, -9.4], 3.0),
                         ("robust_fail", 0))
        self.assertEqual(xcheck.ensemble_verdict([0.5, -2.9, 1.0], 3.0),
                         ("robust_pass", 3))
        self.assertEqual(xcheck.ensemble_verdict([2.0, 5.0, -4.0], 3.0),
                         ("indeterminate", 1))
        self.assertEqual(xcheck.ensemble_verdict([3.0], 3.0),
                         ("robust_pass", 1))

    def test_noise_free_ensemble_is_degenerate(self):
        """Without seeded noise terms every seed reproduces the same
        bitstream: zero spread, the verdict is the committed draw's, and
        seed 1 re-derives the committed side exactly."""
        with tempfile.TemporaryDirectory() as td:
            p = dict(model.PARAM_DEFAULTS)
            q = dict(p, comparator_offset=p["comparator_offset"] + 1e-4)
            entry = xcheck.finalise_entry(self.compare(pathlib.Path(td), q, p),
                                          long=True)
            leg = entry["legs"]["sndr_inband_3db"]
            ens = leg["seed_ensemble"]
            self.assertEqual(ens["n_seeds"], xcheck.SEED_ENSEMBLE_N)
            self.assertEqual(ens["spread_db"], 0.0)
            self.assertEqual(leg["verdict"], "robust_pass")
            self.assertEqual(ens["seed1_delta_vs_committed_db"], 0.0)
            self.assertTrue(ens["seed1_matches_committed_side"])
            self.assertTrue(entry["cross_check_status"].startswith("passed"))

    def test_noisy_b_side_records_its_spread(self):
        """With seeded noise the ensemble spreads and is recorded beside the
        gate; the verdict is one of the three ensemble outcomes, never the
        committed draw alone."""
        with tempfile.TemporaryDirectory() as td:
            p = dict(model.PARAM_DEFAULTS, ktc_noise_var=1e-5)
            entry = xcheck.finalise_entry(self.compare(pathlib.Path(td), p, p),
                                          long=True)
            leg = entry["legs"]["sndr_inband_3db"]
            ens = leg["seed_ensemble"]
            self.assertEqual(ens["n_seeds"], xcheck.SEED_ENSEMBLE_N)
            self.assertGreater(ens["spread_db"], 0.0)
            self.assertIn(leg["verdict"],
                          ("robust_fail", "robust_pass", "indeterminate"))
            self.assertTrue(ens["seed1_matches_committed_side"])
            lo, hi = (ens["delta_signed_db"]["min"],
                      ens["delta_signed_db"]["max"])
            self.assertLessEqual(lo, hi)
            self.assertLessEqual(ens["spread_db"], hi - lo + 1e-9)

    def test_missing_t_bitstream_reported_uncrosschecked(self):
        with tempfile.TemporaryDirectory() as td:
            entry = xcheck.finalise_entry(
                xcheck.no_t_samples_entry(write_corner(pathlib.Path(td)),
                                          long=True), long=True)
            self.assertTrue(entry["cross_check_status"].startswith("uncross-checked"))
            self.assertIn("samples-long", entry["error"])

    def test_long_record_header_names_the_corrigendum(self):
        rec = xcheck.build_record([], long=True)
        self.assertIn("DR-001-corrigendum-01", rec["method_basis"])
        self.assertIn("4096", rec["corrigendum_length_evidence"])
        self.assertIn("sndr_inband_3db", rec["acceptance_gates"])
        self.assertIn("seed", rec["acceptance_gates"]["sndr_inband_3db"])
        self.assertIn("indeterminate", rec["acceptance_gates"]["sndr_inband_3db"])
        self.assertIn("indeterminate", rec["dr001_acceptance"])
        self.assertIn("declined", rec["acceptance_gates"]["reported_not_gating"])


class ModelIdentityBinding(unittest.TestCase):
    """Evidence made by one model.py is never joined to results of another
    (PR #257 review): the archived B sides predate DR-013's 0.3/0.3 loop."""

    CORNER = HERE / "corners" / "tt-1.800V-27C.json"
    B_SIDE = HERE / "xcheck-sides-long" / "bx-tt-1.800V-27C.json"
    T = REPO / "sim/modulator-tran/samples-long/tt-1.800V-27C.json"

    def test_archived_inputs_give_unavailable_not_a_verdict(self):
        if not run.model_identity_mismatch(
                json.loads(self.B_SIDE.read_text()).get("code_sha256")) is None:
            entry = xcheck.finalise_entry(
                xcheck.compare_corner(self.CORNER, self.B_SIDE, self.T,
                                      long=True), long=True)
            leg = entry["legs"]["sndr_inband_3db"]
            self.assertEqual(leg["verdict"], "unavailable")
            self.assertIn("unavailable", leg["seed_ensemble"])
            self.assertTrue(entry["cross_check_status"]
                            .startswith("unavailable"))
        else:
            self.skipTest("archived B sides match the current model.py")

    def test_cross_check_status_refuses_foreign_record(self):
        with tempfile.TemporaryDirectory() as td:
            rec = {"code_sha256": {run.MODEL_KEY: "0" * 64},
                   "corners": [{"corner_id": "c", "cross_check_status": "passed"}]}
            path = pathlib.Path(td) / "r.json"
            path.write_text(json.dumps(rec))
            self.assertTrue(run.cross_check_status(path, "c")
                            .startswith("unavailable"))
            rec["code_sha256"] = run.code_state()["code_sha256"]
            path.write_text(json.dumps(rec))
            self.assertEqual(run.cross_check_status(path, "c"), "passed")

    def test_missing_stamp_is_a_mismatch(self):
        self.assertIsNotNone(run.model_identity_mismatch(None))
        self.assertIsNone(run.model_identity_mismatch(
            run.code_state()["code_sha256"]))


class TestXcheckTIdentity(unittest.TestCase):
    """The comparator must not grade a B side against T samples it was not
    generated from, nor against T evidence from another circuit."""

    CORNER = HERE / "corners/tt-1.800V-27C.json"
    SHIPPED = (REPO / "sim/modulator-tran/samples-record-c0p3-netlist430e"
               / "tt-1.800V-27C.json")

    def _run(self, t_samples, long=False):
        with tempfile.TemporaryDirectory() as td:
            td = pathlib.Path(td)
            with contextlib.redirect_stdout(io.StringIO()):
                run.main(["--xcheck", "--corner-file", str(self.CORNER),
                          "--t-samples", str(t_samples),
                          "--out", str(td / "b.json")])
                argv = ["--corner", str(self.CORNER), "--b-side",
                        str(td / "b.json"), "--record", str(td / "c.json")]
                xcheck.main(argv + (["--long"] if long else []))
            return json.loads((td / "c.json").read_text())["corners"][0]

    def test_fresh_b_side_on_other_t_samples_is_unavailable(self):
        e = self._run(self.SHIPPED)
        self.assertIn("unavailable", e)
        self.assertTrue(e["cross_check_status"].startswith("unavailable"))
        self.assertNotIn("legs", e)

    def test_b_side_on_selected_samples_but_foreign_circuit_is_unavailable(self):
        t = xcheck.T_SAMPLES_DIRS[True] / "tt-1.800V-27C.json"
        e = self._run(t, long=True)
        self.assertIn("modulator netlist", e["unavailable"])
        self.assertTrue(e["cross_check_status"].startswith("unavailable"))

    def test_matching_identity_is_not_flagged(self):
        b = {"t_samples_sha256": xcheck.sha256(self.SHIPPED),
             "t_samples_file": "x"}
        with mock.patch.object(xcheck, "T_RECORDS", {
                False: REPO / "sim/modulator-tran/record-c0p3-netlist430e.json"}):
            self.assertIsNone(xcheck.t_identity_mismatch(b, self.SHIPPED))


if __name__ == "__main__":
    unittest.main()
