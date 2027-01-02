"""Tests for the comparator-decision runner's derivations and admission gates.

Run: python3 -I -m unittest discover -s sim/comparator-decision -p 'test_*.py'

No fleet, no ngspice, no klt: `run_klt` and `require_pinned_stamp` are patched and the
runner's HERE / .partials / .artifacts are redirected into a temporary
directory, so the committed record.json is never read or written. `shas()` is
NOT patched -- the real request and deck files are copied into the temporary
HERE, so the .partials hash gate is exercised as written.

What is pinned here:

- the model-B conversions (volts at the integrator-2 output -> x2 FS units)
  and the offset / hysteresis inversion, including its sign;
- that the decision-time limit is the *measured* phi1 width, not the bare
  half-period;
- that a comparator which never resolves inside the window is reported as a
  graded failure carrying a number, not as a missing measurement;
- that a partial grid, or a grid whose admission measurement is absent,
  writes no record;
- that the staircase the bench actually generates brackets the trip point,
  steps by the designed amount, and never asks for a decision on an exactly
  zero differential (which would be a metastable bench artefact);
- that an unbracketed corner reports WHICH bracket grounds it failed
  (`bracket_failures`), that a corner bracketed only by the sweep's own edge
  (margin 0) still counts, and that 44/45 bracketed corners keep the record
  at `pass = false`;
- that the committed `record.json`'s `unbracketed_corner_dispositions` block
  is what the generator emits for that record's own corners -- decision
  record and probe pointers included, in the committed key order -- so a
  `--record` run on the same inputs cannot drop them;
- that the one-corner trip probe grades flips with the committed grid
  request's own six expressions, each defined before it is used and printed
  once, and samples its per-clock held values with the grid's hold expression
  (issue #613), so the two cannot drift apart unnoticed;
- that the trip request's own expressions, run on synthetic waveforms, time
  a flip on the sweep's last clock where it lands rather than clipping it to
  a sentinel inside the window, capture samples right up to each window's
  end, and fail a missing flip on its flag while still landing on a valid
  clock (issue #622);
- that the committed record's `trip` request pin resolves to the frozen
  pre-#622 request kept beside the regenerated one, which differs from it in
  the two flip sentinels and nothing else.
"""
import contextlib
import io
import json
import math
import os
import pathlib
import re
import shutil
import sys
import tempfile
import unittest
from unittest import mock

HERE = pathlib.Path(__file__).resolve().parent
# `sim/` is not on sys.path under `python3 -I`: isolated mode drops CWD and
# PYTHONPATH, and `discover -s sim/comparator-decision` puts only the bench
# directory there. The runner inserts it itself, inside rtc.load_runner()
# below, which is too late for this import.
sys.path.insert(0, str(HERE.parent))

import runner_test_common as rtc                                    # noqa: E402

RUNNER = rtc.load_runner("run_decision_under_test", HERE / "run_decision.py")
MR = RUNNER.MR
SC = sys.modules["settling_common"]
GRID_POINTS = SC.GRID_POINTS

PROCESS = ("tt", "ss", "ff", "sf", "fs")
VDDA = ("1.620", "1.800", "1.980")
TEMP = ("-40", "27", "125")
CORNER_IDS = tuple(f"{p}/{v}V/{t}C" for p in PROCESS for v in VDDA for t in TEMP)


# --------------------------------------------------------------- derivations

class DerivationCase(unittest.TestCase):

    def test_parse_corner_reads_klt_corner_ids(self):
        self.assertEqual(RUNNER.parse_corner("ss/1.620V/-40C"),
                         {"process": "ss", "vdda_V": 1.62, "temperature_C": -40.0})
        self.assertEqual(RUNNER.parse_corner("ff/1.980V/125C"),
                         {"process": "ff", "vdda_V": 1.98, "temperature_C": 125.0})

    def test_parse_corner_rejects_anything_else(self):
        for bad in ("tt_1p800_27", "tt/1.8/27", "xx/1.800V/27C", "tt/1.800V"):
            with self.assertRaises(ValueError):
                RUNNER.parse_corner(bad)

    def test_fs_uses_1v2_per_x2_unit(self):
        # One model-B x2 unit is 1.2 V of differential output at integrator 2.
        self.assertEqual(MR.FS_VOLTS, 1.2)
        self.assertAlmostEqual(RUNNER.fs(1.2), 1.0)
        self.assertAlmostEqual(RUNNER.fs(-600e-6), -5e-4)
        self.assertIsNone(RUNNER.fs(None))

    def test_offset_hysteresis_inverts_the_model_b_thresholds(self):
        # Model B trips to +1 at x2 = +h/2 - off and back to -1 at -h/2 - off.
        off, h = 0.3e-3, 0.8e-3
        up, dn = h / 2 - off, -h / 2 - off
        got_off, got_h = RUNNER.offset_hysteresis(up, dn)
        self.assertAlmostEqual(got_off, off, places=12)
        self.assertAlmostEqual(got_h, h, places=12)

    def test_offset_hysteresis_is_zero_for_a_symmetric_comparator(self):
        self.assertEqual(RUNNER.offset_hysteresis(0.0, 0.0), (0.0, 0.0))

    def test_negative_hysteresis_is_reported_not_clamped(self):
        # A falling trip ABOVE the rising one cannot come from hysteresis; the
        # record has to show it rather than hide it behind a max(0, .).
        off, h = RUNNER.offset_hysteresis(-1e-4, +2e-4)
        self.assertLess(h, 0.0)
        self.assertAlmostEqual(off, -0.5e-4)

    def test_quantization_bounds_a_hysteresis_free_comparator_at_one_step(self):
        # The sweep shows the comparator only grid points `step` apart, so an
        # ideal comparator trips one step apart in the two directions and
        # reads h = step. The bench must therefore report an upper bound, not
        # a measurement: a raw difference of one step means h in [0, step).
        step = 500e-6
        q = RUNNER.quantization(+250e-6, -250e-6, step)
        self.assertAlmostEqual(q["hysteresis_upper_bound_V"], step)
        self.assertEqual(q["hysteresis_lower_bound_V"], 0.0)
        self.assertAlmostEqual(q["offset_half_width_V"], step / 2)

    def test_quantization_lower_bound_bites_on_a_wide_reading(self):
        step = 500e-6
        q = RUNNER.quantization(+2000e-6, -2000e-6, step)
        self.assertAlmostEqual(q["hysteresis_upper_bound_V"], 4000e-6)
        self.assertAlmostEqual(q["hysteresis_lower_bound_V"], 3000e-6)

    def test_quantization_needs_a_step_and_both_trips(self):
        self.assertIsNone(RUNNER.quantization(1e-4, -1e-4, None))
        self.assertIsNone(RUNNER.quantization(None, -1e-4, 5e-4))
        self.assertIsNone(RUNNER.quantization(1e-4, -1e-4, 0.0))

    def test_bracketed_accepts_a_clean_sweep(self):
        self.assertTrue(RUNNER.bracketed(trip_corner()))

    def test_bracketed_rejects_a_sweep_that_never_flipped(self):
        # The real failure mode seen on the 2026-11-13 grid: the up sweep
        # never reached the trip, so v_trip_up was the sentinel the deck
        # substitutes to keep later expressions finite -- a finite number
        # that is not a trip point.
        c = trip_corner()
        c["flip_up"] = 0.0
        self.assertFalse(RUNNER.bracketed(c))

    def test_bracketed_rejects_a_trip_on_a_sweeps_first_clock(self):
        c = trip_corner()
        c["k_up"] = MR.TRIP_UP_FIRST
        self.assertFalse(RUNNER.bracketed(c))
        c = trip_corner()
        c["k_dn"] = MR.TRIP_DN_LAST + 1
        self.assertFalse(RUNNER.bracketed(c))

    def test_bracketed_rejects_a_sweep_that_moved_the_wrong_way_or_not_at_all(self):
        for key, bad in (("step_up", -5e-4), ("step_dn", +5e-4),
                         ("span_up", -4e-3), ("span_dn", +4e-3),
                         ("step_up", MR.SWEEP_FLOOR_V / 2), ("span_up", None)):
            c = trip_corner()
            c[key] = bad
            self.assertFalse(RUNNER.bracketed(c), f"{key}={bad} should not bracket")

    def test_bracket_failures_is_empty_exactly_when_bracketed(self):
        self.assertEqual(RUNNER.bracket_failures(trip_corner()), [])
        base = trip_corner()
        for key, bad in (("flip_up", 0.0), ("flip_dn", 0.0),
                         ("k_up", MR.TRIP_UP_FIRST), ("k_dn", MR.TRIP_DN_LAST + 1),
                         ("step_up", -5e-4), ("step_dn", +5e-4),
                         ("span_up", None), ("span_dn", +4e-3)):
            c = dict(base)
            c[key] = bad
            self.assertEqual(RUNNER.bracket_failures(c) != [], not RUNNER.bracketed(c),
                             f"{key}={bad}: the two derivations must agree")

    def test_bracket_failures_names_all_three_grounds_of_the_failing_corner(self):
        # sf/1.620V/-40C on the 2026-11-13 grid, rebuilt from the committed
        # record's variants.trip.corners: one never-high decision produces
        # three grounds at once -- flip_up absent, the sentinel k_dn a full
        # clock below the falling window, and step_dn carrying the rising
        # step's sign. A bare False hides which part of the sweep broke.
        c = trip_corner(up=-1.4096e-3, dn=-1.4096e-3, step=576.439e-6)
        c.update({"flip_up": 0.0, "flip_dn": 1.0, "k_up": 12, "k_dn": 12,
                  "step_dn": 576.439e-6,
                  "span_up": 5.499276e-3, "span_dn": -1.505453e-3})
        self.assertEqual(RUNNER.bracket_failures(c), ["flip_up", "k_dn", "step_dn"])
        self.assertFalse(RUNNER.bracketed(c))

    def test_bracketed_accepts_the_corner_the_old_criterion_prose_misdescribed(self):
        # ss/1.620V/-40C on the 2026-11-13 grid: both spans clear the
        # SWEEP_FLOOR_V direction floor by >20x yet sit far below any mV
        # figure. It brackets, and it always did -- the committed record's
        # pass_criterion claimed a "+/-3.5 mV" span gate bracketed() never
        # enforced (issue #190).
        c = trip_corner()
        c["span_up"] = 4.501356182004e-05
        c["span_dn"] = -5.94389624179e-05
        self.assertTrue(RUNNER.bracketed(c))
        # "at least" is the right word: a move of exactly the floor is a move
        c = trip_corner()
        c["step_up"] = MR.SWEEP_FLOOR_V
        self.assertTrue(RUNNER.bracketed(c))

    def test_bracket_margin_says_how_central_each_trip_was(self):
        mid = (MR.TRIP_UP_FIRST + MR.TRIP_UP_LAST) // 2
        m = RUNNER.bracket_margin({"k_up": mid, "k_dn": MR.TRIP_DN_LAST})
        self.assertEqual(m["up"], min(mid - MR.TRIP_UP_FIRST, MR.TRIP_UP_LAST - mid))
        self.assertEqual(m["dn"], 0)        # found on the sweep's own last clock
        self.assertEqual(RUNNER.bracket_margin({}), {"up": None, "dn": None})

    def test_offset_hysteresis_passes_missing_values_through(self):
        self.assertEqual(RUNNER.offset_hysteresis(None, 1e-3), (None, None))

    def test_decision_limit_is_the_measured_phi1_width(self):
        # Not the bare 97.65625 ns half-period: clkgen spends part of each
        # half on the non-overlap gaps, so the limit is what phi1 delivered.
        self.assertEqual(RUNNER.decision_limit(97.82e-9), 97.82e-9)
        self.assertNotEqual(RUNNER.decision_limit(97.82e-9), MR.T_HALF)

    def test_worst_picks_the_largest_and_skips_valueless_corners(self):
        c = {"a": {"x": 1.0}, "b": {"x": 3.0}, "c": {"x": None}, "d": {"x": -9.0}}
        self.assertEqual(RUNNER.worst(c, "x"), ("b", 3.0))
        self.assertEqual(RUNNER.worst(c, "x", sign=-1), ("d", -9.0))
        self.assertEqual(RUNNER.worst_abs(c, "x"), ("d", -9.0))
        self.assertEqual(RUNNER.worst({"a": {"x": None}}, "x"), (None, None))


class UnbracketedDispositionCase(unittest.TestCase):
    """`unbracketed_dispositions()` against the committed record and synthetic corners."""

    ANNOTATED = "sf/1.620V/-40C"
    PLAIN = "tt/1.800V/27C"
    maxDiff = None

    def committed(self):
        record = json.loads((HERE / "record.json").read_text())
        return record, record["derived"]["unbracketed_corner_dispositions"]

    def unbracketed(self):
        bad = trip_corner()
        bad["flip_dn"] = 0.0
        return bad

    def expected(self, failures):
        _record, committed = self.committed()
        pointers = {k: v for k, v in committed[self.ANNOTATED].items() if k != "bracket_failures"}
        return {"bracket_failures": failures, **pointers}

    def test_the_committed_block_is_regenerated_from_the_committed_corners(self):
        record, committed = self.committed()
        got = RUNNER.unbracketed_dispositions(record["variants"]["trip"]["corners"])
        self.assertEqual(got, committed)
        self.assertEqual(json.dumps(got), json.dumps(committed))

    def test_the_committed_pointers_are_repo_relative_and_resolve_to_files(self):
        _record, committed = self.committed()
        entry = committed[self.ANNOTATED]
        self.assertEqual(list(entry), ["bracket_failures", "disposition", "probe"])
        for key in ("disposition", "probe"):
            self.assertFalse(pathlib.Path(entry[key]).is_absolute(), key)
            self.assertTrue((HERE.parents[1] / entry[key]).is_file(), entry[key])

    def test_an_annotated_corner_carries_the_pointers_after_its_own_grounds(self):
        got = RUNNER.unbracketed_dispositions({self.ANNOTATED: self.unbracketed()})
        self.assertEqual(got, {self.ANNOTATED: self.expected(["flip_dn"])})
        self.assertEqual(list(got[self.ANNOTATED]), ["bracket_failures", "disposition", "probe"])

    def test_an_unannotated_corner_reports_its_grounds_alone(self):
        got = RUNNER.unbracketed_dispositions({self.ANNOTATED: self.unbracketed(),
                                               self.PLAIN: self.unbracketed()})
        self.assertEqual(got, {self.ANNOTATED: self.expected(["flip_dn"]),
                               self.PLAIN: {"bracket_failures": ["flip_dn"]}})
        self.assertEqual(list(got[self.PLAIN]), ["bracket_failures"])

    def test_a_bracketed_corner_contributes_no_entry_even_when_annotated(self):
        self.assertEqual(RUNNER.unbracketed_dispositions({self.ANNOTATED: trip_corner(),
                                                          self.PLAIN: trip_corner()}), {})

    def test_an_annotated_corner_absent_from_the_grid_contributes_no_entry(self):
        self.assertEqual(RUNNER.unbracketed_dispositions({self.PLAIN: self.unbracketed()}),
                         {self.PLAIN: {"bracket_failures": ["flip_dn"]}})


# ----------------------------------------------------------- bench geometry

PHI1_DELAY = 0.86e-9      # phi1 rise after the clk edge, tt / 27 C / 1.8 V
PHI1_HIGH = 97.8e-9       # phi1 high time at the same corner
O2D_MOVE = -50e-9         # o2d takes clock n's value this long before edge n
                          # (mid-phi2 of clock n-1, where the integrator moves)


class Vec:
    """The least a vector needs for the trip request's expressions to run on
    a synthetic waveform without ngspice: elementwise arithmetic and
    comparisons that yield 1.0 / 0.0, as ngspice's do."""

    __slots__ = ("x",)

    def __init__(self, x):
        self.x = list(x)

    def _pair(self, other):
        if isinstance(other, Vec):
            return self.x, other.x
        return self.x, [float(other)] * len(self.x)

    def _op(self, other, fn):
        a, b = self._pair(other)
        return Vec(fn(p, q) for p, q in zip(a, b))

    def __add__(self, o): return self._op(o, lambda p, q: p + q)
    def __radd__(self, o): return self._op(o, lambda p, q: q + p)
    def __sub__(self, o): return self._op(o, lambda p, q: p - q)
    def __rsub__(self, o): return self._op(o, lambda p, q: q - p)
    def __mul__(self, o): return self._op(o, lambda p, q: p * q)
    def __rmul__(self, o): return self._op(o, lambda p, q: q * p)
    def __truediv__(self, o): return self._op(o, lambda p, q: p / q)
    def __rtruediv__(self, o): return self._op(o, lambda p, q: q / p)
    def __ge__(self, o): return self._op(o, lambda p, q: 1.0 if p >= q else 0.0)
    def __le__(self, o): return self._op(o, lambda p, q: 1.0 if p <= q else 0.0)
    def __lt__(self, o): return self._op(o, lambda p, q: 1.0 if p < q else 0.0)


_EXPR_WORDS = {"time": "T", "ge": ">=", "le": "<=", "lt": "<", "gt": ">",
               "vecmin": "_vecmin", "vecmax": "_vecmax", "mean": "_mean",
               "floor": "_floor", "abs": "_abs"}


def as_python(expr):
    """A generated ngspice expression as the Python expression it spells."""
    py = re.sub(r"\b[A-Za-z_]\w*\b", lambda m: _EXPR_WORDS.get(m[0], m[0]), expr)
    return re.sub(r"v\(([^()]+)\)", r'V["\1"]', py)


def evaluate(measurements, vectors, names=None):
    """Run a measurement list in order on `vectors`, as the request does.

    Each result is visible to the rows after it, which is how `k_up` reads
    `tflip_up` and `v_trip_up` reads `t_up`.
    """
    ns = {"V": vectors, "T": vectors["time"],
          "_vecmin": lambda v: min(v.x), "_vecmax": lambda v: max(v.x),
          # fsum: a window mean of one held value is that value on every
          # Python (3.11's sum() accumulates rounding; 3.12's does not)
          "_mean": lambda v: math.fsum(v.x) / len(v.x),
          "_floor": lambda x: float(math.floor(x)), "_abs": abs}
    out = {}
    for m in measurements:
        if names is None or m["name"] in names:
            out[m["name"]] = eval(compile(as_python(m["expr"]), f"<{m['name']}>", "eval"),
                                  {"__builtins__": {}}, ns)
            ns[m["name"]] = out[m["name"]]
    return out


def graded_failures(measurements, values):
    """The rows whose limits `values` violates, as klt would report them."""
    bad = []
    for m in measurements:
        lim = m.get("limits")
        v = values.get(m["name"])
        if not lim or v is None:
            continue
        if ("min" in lim and v < lim["min"]) or ("max" in lim and v > lim["max"]):
            bad.append(m["name"])
    return bad


def flip_window(expr):
    """(window end, sentinel) as a `first_time` row spells them."""
    return (float(re.search(r"time le (\S+?)\)", expr)[1]),
            float(re.search(r"\+ (\S+?)\*\(1-", expr)[1]))


def staircase_seen():
    """The designed o2d the comparator is shown at each clock's phi1 rise."""
    _card, sched = MR.trip_input_pwl()
    return {n: (sched[n - 1][3] if n >= 1 else 0.0) for n in range(MR.TRIP_LAST_CLK + 1)}


def trip_waveform(vdda=1.62, rise=None, fall=None, step=1e-9, store_events=True):
    """Synthetic `trip` bench waveforms: every vector the request reads.

    dd holds -vdda, goes to +vdda at `rise` and back at `fall` (None: that
    transition never happens). phi1 rises PHI1_DELAY after every clk edge and
    stays high PHI1_HIGH. o2d is the designed staircase: the value the
    comparator is shown at clock n is on the node from O2D_MOVE before edge
    n, so every hold window of that clock reads it. Samples sit `step` apart
    and at every phi1 edge; `store_events` also puts one at `rise`/`fall`, so
    an on-grid transition is stored at exactly its own time, and an off-grid
    one at the next sample within `step`.
    """
    seen = staircase_seen()
    t_end = MR.T_END["trip"]
    ts = [i * step for i in range(int(t_end / step) + 1)] + [t_end]
    for k in range(MR.TRIP_LAST_CLK + 2):
        ts += [MR.tedge(k) + PHI1_DELAY, MR.tedge(k) + PHI1_DELAY + PHI1_HIGH]
    if store_events:
        ts += [t for t in (rise, fall) if t is not None]
    ts = sorted(set(ts))

    def phi1(t):
        k = math.floor((t - MR.T0 - PHI1_DELAY) / MR.TCLK)
        return vdda if k >= 0 and t < MR.tedge(k) + PHI1_DELAY + PHI1_HIGH else 0.0

    def dd(t):
        return vdda if rise is not None and t >= rise and (fall is None or t < fall) else -vdda

    def o2d(t):
        return seen.get(math.floor((t - MR.T0 - O2D_MOVE) / MR.TCLK), 0.0)

    return {"time": Vec(ts), "vdda": Vec([vdda] * len(ts)), "dd": Vec(map(dd, ts)),
            "o2d": Vec(map(o2d, ts)), "xmod.phi1": Vec(map(phi1, ts))}


class TripExpressionCase(unittest.TestCase):
    """The trip request's own expressions on synthetic waveforms (issue #622).

    `first_time()` is the lesser of the first qualifying sample and the
    sentinel. The sentinel used to be the sweep's last clock edge, INSIDE
    the window, so a flip on that clock -- which lands after its edge -- was
    clipped to the edge: a wrong timestamp (and decision time), windows on
    the right clock only while floor() stayed above the integer, and a clock
    low when it did not.
    """

    @staticmethod
    def rows():
        return MR.VARIANTS["trip"]["measurements"]()

    @staticmethod
    def exprs():
        return {m["name"]: m["expr"] for m in MR.VARIANTS["trip"]["measurements"]()}

    @staticmethod
    def flips(**wave):
        """The six flip rows evaluated on `trip_waveform(**wave)`."""
        return evaluate(MR.VARIANTS["trip"]["measurements"](), trip_waveform(**wave),
                        names=("flip_up", "flip_dn", "tflip_up", "tflip_dn", "k_up", "k_dn"))

    def assert_held(self, got, want, what):
        """Held voltages match their clock's staircase value to 1 pV."""
        for g, w in zip(got, want):
            self.assertAlmostEqual(g, w, delta=1e-12, msg=what)

    def test_the_flip_sentinels_sit_at_each_windows_end(self):
        # Only a sentinel at or beyond the window's last sample cannot win
        # over a qualifying sample; and the window closes W_LEAD before the
        # next edge, so the fallback index is the sweep's last clock with
        # 2 ns to spare instead of floor() on an exact integer.
        exprs = self.exprs()
        for row, last in (("tflip_up", MR.TRIP_UP_LAST), ("tflip_dn", MR.TRIP_DN_LAST)):
            end, sent = flip_window(exprs[row])
            self.assertEqual(f"{sent:.9g}", f"{end:.9g}", row)
            self.assertEqual(f"{end:.9g}", f"{MR.tedge(last + 1) - MR.W_LEAD:.9g}", row)

    def test_a_flip_on_each_sweeps_last_clock_is_timed_where_it_lands(self):
        # dd rises 5 ns after edge 12 and falls 5 ns after edge 23 at 1.62 V:
        # both flips are found, on clocks 12 and 23, at their own samples.
        rise, fall = MR.tedge(MR.TRIP_UP_LAST) + 5e-9, MR.tedge(MR.TRIP_DN_LAST) + 5e-9
        seen = staircase_seen()
        ms = self.rows()
        v = evaluate(ms, trip_waveform(vdda=1.62, rise=rise, fall=fall))
        self.assertEqual((v["flip_up"], v["flip_dn"]), (1.0, 1.0))
        self.assertEqual((v["k_up"], v["k_dn"]), (12.0, 23.0))
        self.assertEqual((v["tflip_up"], v["tflip_dn"]), (rise, fall))
        self.assertEqual((v["t_up"], v["t_dn"]), (MR.tedge(12), MR.tedge(23)))
        # the trip and previous voltages are clock 12/11 and clock 23/22
        self.assert_held((v["v_trip_up"], v["v_prev_up"]), (seen[12], seen[11]), "v_trip_up")
        self.assert_held((v["v_trip_dn"], v["v_prev_dn"]), (seen[23], seen[22]), "v_trip_dn")
        # and each decision time is from that clock's phi1 rise to the flip
        self.assertEqual((v["tphi1_up"], v["tphi1_dn"]),
                         (MR.tedge(12) + PHI1_DELAY, MR.tedge(23) + PHI1_DELAY))
        self.assertEqual((v["tdec_up"], v["tdec_dn"]),
                         (rise - v["tphi1_up"], fall - v["tphi1_dn"]))
        for tdec in (v["tdec_up"], v["tdec_dn"]):
            self.assertAlmostEqual(tdec, 5e-9 - PHI1_DELAY, delta=1e-18)
        self.assertEqual(graded_failures(ms, v), [])

    def test_timestamps_are_the_first_stored_sample_within_a_step(self):
        # The solver stores points at its own times, so the timestamp is the
        # first stored sample past the transition: never before it, never
        # more than one step after it.
        step, late = 0.5e-9, 5.1e-9
        rise, fall = MR.tedge(12) + late, MR.tedge(23) + late
        v = self.flips(step=step, store_events=False, rise=rise, fall=fall)
        self.assertEqual((v["flip_up"], v["flip_dn"]), (1.0, 1.0))
        self.assertEqual((v["k_up"], v["k_dn"]), (12.0, 23.0))
        for row, t in (("tflip_up", rise), ("tflip_dn", fall)):
            self.assertGreater(v[row], t, row)
            self.assertLessEqual(v[row], t + step, row)

    def test_late_samples_near_each_window_end_are_captured(self):
        # Both windows include their own end. A flip stored anywhere in the
        # sweep's last clock -- up to the very last sample -- is timed at
        # that sample and still graded to that clock.
        exprs = self.exprs()
        up_end, _ = flip_window(exprs["tflip_up"])
        dn_end, _ = flip_window(exprs["tflip_dn"])
        step = 2e-9
        for t in (up_end - 3 * step, up_end - step, up_end):
            v = self.flips(step=step, rise=t, fall=MR.tedge(19) + 3e-9)
            self.assertEqual((v["flip_up"], v["tflip_up"], v["k_up"]), (1.0, t, 12.0), t)
        for t in (dn_end - 3 * step, dn_end - step, dn_end):
            v = self.flips(step=step, rise=MR.tedge(8) + 2e-9, fall=t)
            self.assertEqual((v["flip_dn"], v["tflip_dn"], v["k_dn"]), (1.0, t, 23.0), t)

    def test_a_sample_anywhere_in_a_window_is_timed_at_itself(self):
        # The same, swept: every sample of each window beats the sentinel,
        # from the first (an already-flipped decision, which the index gate
        # then fails) to the last.
        exprs = self.exprs()
        step = 2e-9
        for row, flip, other in (("tflip_up", "rise", {"fall": MR.tedge(19) + 3e-9}),
                                 ("tflip_dn", "fall", {"rise": MR.tedge(8) + 2e-9})):
            end, _ = flip_window(exprs[row])
            start = float(re.search(r"time ge (\S+?)\)", exprs[row])[1])
            for t in [start + i * (end - start) / 12 for i in range(12)] + [end]:
                v = self.flips(step=step, **{flip: t}, **other)
                self.assertEqual(v[row], t, (row, t))

    def test_a_missing_flip_fails_its_flag_and_lands_on_the_sweeps_last_clock(self):
        # No rising transition: flip_up fails grading, and every row built
        # on tflip_up is still finite and on a valid in-window clock (the
        # last of the rising sweep). The decision is still low when the
        # falling window opens, so k_dn and step_dn fail with it -- the three
        # grounds of the 2026-11-13 sf/1.620V/-40C corner, through the
        # expressions themselves.
        seen = staircase_seen()
        ms = self.rows()
        v = evaluate(ms, trip_waveform(rise=None, fall=None))
        self.assertEqual(v["flip_up"], 0.0)
        self.assertEqual(graded_failures(ms, v), ["flip_up", "k_dn", "step_dn"])
        self.assertTrue(all(math.isfinite(x) for x in v.values()))
        self.assertEqual(v["tflip_up"], flip_window(self.exprs()["tflip_up"])[0])
        self.assertEqual((v["k_up"], v["t_up"]), (12.0, MR.tedge(12)))
        self.assertTrue(MR.TRIP_UP_FIRST + 1 <= v["k_up"] <= MR.TRIP_UP_LAST)
        self.assert_held((v["v_trip_up"], v["v_prev_up"]), (seen[12], seen[11]), "v_trip_up")
        self.assertEqual(v["tphi1_up"], MR.tedge(12) + PHI1_DELAY)
        self.assertAlmostEqual(v["tdec_up"], v["tflip_up"] - v["tphi1_up"], delta=1e-18)
        # No falling transition, after a rising flip on clock 8: flip_dn fails
        # grading, the fallback is the last clock of the falling sweep, and
        # the earlier flip keeps its measured time and index.
        rise = MR.tedge(8) + 2e-9
        v = evaluate(ms, trip_waveform(rise=rise, fall=None))
        self.assertEqual(v["flip_dn"], 0.0)
        self.assertEqual(graded_failures(ms, v), ["flip_dn"])
        self.assertTrue(all(math.isfinite(x) for x in v.values()))
        self.assertEqual(v["tflip_dn"], flip_window(self.exprs()["tflip_dn"])[0])
        self.assertEqual((v["k_dn"], v["t_dn"]), (23.0, MR.tedge(23)))
        self.assertTrue(MR.TRIP_DN_FIRST + 1 <= v["k_dn"] <= MR.TRIP_DN_LAST)
        self.assert_held((v["v_trip_dn"], v["v_prev_dn"]), (seen[23], seen[22]), "v_trip_dn")
        self.assertEqual(v["tphi1_dn"], MR.tedge(23) + PHI1_DELAY)
        self.assertAlmostEqual(v["tdec_dn"], v["tflip_dn"] - v["tphi1_dn"], delta=1e-18)
        self.assertEqual((v["flip_up"], v["k_up"], v["tflip_up"]), (1.0, 8.0, rise))
        self.assert_held((v["v_trip_up"], v["v_prev_up"]), (seen[8], seen[7]), "v_trip_up")

    def test_early_flips_keep_their_own_clock_time_and_windows(self):
        rise, fall = MR.tedge(8) + 2e-9, MR.tedge(19) + 3e-9
        seen = staircase_seen()
        ms = self.rows()
        v = evaluate(ms, trip_waveform(rise=rise, fall=fall))
        self.assertEqual((v["flip_up"], v["k_up"], v["tflip_up"]), (1.0, 8.0, rise))
        self.assertEqual((v["flip_dn"], v["k_dn"], v["tflip_dn"]), (1.0, 19.0, fall))
        self.assert_held((v["v_trip_up"], v["v_prev_up"]), (seen[8], seen[7]), "v_trip_up")
        self.assert_held((v["v_trip_dn"], v["v_prev_dn"]), (seen[19], seen[18]), "v_trip_dn")
        self.assertEqual((v["tdec_up"], v["tdec_dn"]),
                         (rise - v["tphi1_up"], fall - v["tphi1_dn"]))
        for tdec, late in ((v["tdec_up"], 2e-9), (v["tdec_dn"], 3e-9)):
            self.assertAlmostEqual(tdec, late - PHI1_DELAY, delta=1e-18)
        self.assertEqual(graded_failures(ms, v), [])
        # phi1's fall is not a stored sample: the width is read to the
        # sample before it, i.e. to within one step
        self.assertTrue(PHI1_HIGH - 1e-9 <= v["phi1_width"] <= PHI1_HIGH, v["phi1_width"])


class TripProbeCase(unittest.TestCase):
    @staticmethod
    def control_lines():
        """The probe's control block as (lines, [(name, expr), ...] in `let` order)."""
        import run_trip_probe as probe

        lines = probe.control_block(MR.T_END["trip"]).splitlines()
        lets = [tuple(ln[len("let "):].split(" = ", 1))
                for ln in lines if ln.startswith("let ")]
        return lines, lets

    @staticmethod
    def committed_trip_request():
        request = json.loads((HERE / "request_trip.json").read_text())
        return {m["name"]: m["expr"] for m in request["measurements"]}

    def test_flip_grading_is_the_committed_grid_request_in_dependency_order(self):
        # Issue #613: the probe used to rebuild the flip windows, thresholds,
        # fallback times and clock indices beside the grid's, and a change to
        # its copy alone (a 60 % rising threshold) passed every test here.
        # The probe's six flip rows are now compared with the request the
        # record was produced from, not with a second call of the generator.
        import run_trip_probe as probe

        grid = self.committed_trip_request()
        lines, lets = self.control_lines()
        names = [n for n, _expr in lets]
        # the six rows themselves, in the order the request evaluates them
        self.assertEqual(probe.FLIP_ROWS,
                         ("flip_up", "flip_dn", "tflip_up", "tflip_dn", "k_up", "k_dn"))
        self.assertEqual([n for n in grid if n in probe.FLIP_ROWS], list(probe.FLIP_ROWS))
        for row in probe.FLIP_ROWS:
            self.assertEqual(names.count(row), 1, f"{row} is defined {names.count(row)} times")
            self.assertEqual(dict(lets)[row], grid[row],
                             f"{row} is not the committed grid expression")
            # one scalar per `print`, and only once: run() keys scalars by name
            self.assertEqual(lines.count(f"print {row}"), 1)
            self.assertGreater(lines.index(f"print {row}"),
                               lines.index(f"let {row} = {grid[row]}"))
        # Every grid row an emitted expression reads must already be defined:
        # ngspice evaluates the block top to bottom, so `k_up` needs `tflip_up`
        # first, and a grid expression that grew a dependency on a row the
        # probe does not emit would otherwise only fail inside the simulator.
        for i, (name, expr) in enumerate(lets):
            for ref in re.findall(r"[A-Za-z_]\w*", expr):
                if ref in grid:
                    self.assertIn(ref, names[:i], f"{name} reads {ref} before it is defined")
        self.assertLess(names.index("tflip_up"), names.index("k_up"))
        self.assertLess(names.index("tflip_dn"), names.index("k_dn"))

    def test_per_clock_hold_is_the_grid_hold_expression(self):
        # The probe reconstructs `span_up`/`span_dn` from its own per-clock
        # held samples (run_trip_probe.trip_measurements), so those samples
        # have to be the grid's hold expression on the grid's hold window:
        # the difference of two of them is the committed span row, verbatim.
        import run_trip_probe as probe

        grid = self.committed_trip_request()
        _lines, lets = self.control_lines()
        held = dict(lets)
        o2d = {k: held[f"o2d_{k}"] for k in probe.CLOCKS}
        self.assertEqual(f"{o2d[MR.TRIP_UP_LAST]} - {o2d[MR.TRIP_UP_FIRST]}", grid["span_up"])
        self.assertEqual(f"{o2d[MR.TRIP_DN_LAST]} - {o2d[MR.TRIP_DN_FIRST]}", grid["span_dn"])
        # ... and every other node is sampled by that expression on that window
        for k in probe.CLOCKS:
            for tag in ("o1d", "dd", "cmpd"):
                self.assertEqual(held[f"{tag}_{k}"], o2d[k].replace("v(o2d)", f"v({tag})"))
        self.assertEqual(len(lets), 4 * len(probe.CLOCKS) + len(probe.FLIP_ROWS))

    def test_same_netlist_reproduces_historical_failed_bracket(self):
        import run_trip_probe as probe

        historical = json.loads((HERE / "trip-probe-i150.json").read_text())
        grid = json.loads((HERE / "record.json").read_text())
        flips = {k: historical["cross_check"][k]["probe"] for k in probe.FLIP_ROWS}
        trip = probe.trip_measurements(historical["per_clock"], flips)
        self.assertEqual(RUNNER.bracket_failures(trip), ["flip_up", "k_dn", "step_dn"])
        checks = probe.cross_check({**historical, "trip_measurements": trip}, grid)
        self.assertEqual(len(checks), 14)
        self.assertTrue(all(row["match"] for row in checks.values()))

    def test_revised_netlist_brackets_independently_of_historical_grid(self):
        import run_trip_probe as probe

        revised = json.loads((HERE / "trip-probe-i150-d07a9014.json").read_text())
        grid = json.loads((HERE / "record.json").read_text())
        self.assertNotEqual(revised["netlist_sha256"], grid["netlist_sha256"])
        trip = probe.trip_measurements(revised["per_clock"], revised["trip_measurements"])
        self.assertEqual(trip, revised["trip_measurements"])
        self.assertEqual((trip["k_up"], trip["k_dn"]), (8, 19))
        self.assertEqual(RUNNER.bracket_failures(trip), [])
        self.assertIsNone(probe.cross_check(revised, grid))

    def test_held_window_is_compared_with_the_one_clock_lagged_schedule(self):
        import run_trip_probe as probe

        _card, sched = MR.trip_input_pwl()
        vals = {}
        for k in probe.CLOCKS:
            # what the held window sees: the previous clock's update
            vals[f"o1d_{k}"] = sched[k - 1][2] if k >= 1 else 0.0
            vals[f"o2d_{k}"] = sched[k - 1][3] if k >= 1 else 0.0
            vals[f"dd_{k}"] = vals[f"cmpd_{k}"] = -1.0
        rows = probe.per_clock_table(vals, 1.8)
        # clock 0: no charge has moved, so the designed reference is 0, not sched[0]
        self.assertEqual(rows[0]["designed_o1d_V"], 0.0)
        for k in range(1, len(rows)):
            self.assertEqual(rows[k]["designed_o1d_V"], sched[k - 1][2])
            self.assertEqual(rows[k]["designed_o2d_seen_V"], sched[k - 1][3])
        answers = probe.probe_answers(rows)
        self.assertTrue(all(e == 0.0 for e in answers["o1d_held_minus_designed_V"]))
        # an unlagged schedule would publish a spurious error at a transition
        self.assertTrue(any(sched[k][2] != sched[k - 1][2] for k in range(1, len(rows))))

    def test_main_saves_a_comparable_mismatch_and_exits_zero(self):
        import run_trip_probe as probe

        historical = json.loads((HERE / "trip-probe-i150.json").read_text())
        vals = {f"{tag}_{r['clock']}": r[f"{tag}_held_V"]
                for r in historical["per_clock"] for tag in ("o1d", "o2d", "dd", "cmpd")}
        vals.update({k: historical["cross_check"][k]["probe"] for k in probe.FLIP_ROWS})
        self.assertEqual(vals["flip_up"], 0.0, "the historical up sweep never went high")
        vals["flip_up"] = 1.0
        log = "\n".join(historical["diagnostics_seen"]) + "\n"
        corner = historical["corner"]

        tmp = pathlib.Path(tempfile.mkdtemp(prefix="test-trip-probe-"))
        self.addCleanup(lambda: shutil.rmtree(tmp, ignore_errors=True))
        here, work = tmp / "bench", tmp / "work"
        here.mkdir()
        work.mkdir()
        shutil.copy2(HERE / "record.json", here / "record.json")
        name = "trip-probe-mismatch.json"
        out, err = io.StringIO(), io.StringIO()
        with contextlib.ExitStack() as st:
            st.enter_context(mock.patch.object(probe, "HERE", here))
            st.enter_context(mock.patch.object(probe, "run", lambda deck, ng: (vals, log)))
            st.enter_context(mock.patch.object(
                probe, "netlist_hashes", lambda: historical["netlist_sha256"]))
            st.enter_context(mock.patch.object(
                probe, "ngspice_version", lambda: historical["ngspice"]))
            st.enter_context(mock.patch.object(
                probe, "pdk_stamp",
                lambda variant, pdk_root: (pathlib.Path("/fake/pdk"), rtc.PIN["sources_stamp"])))
            st.enter_context(mock.patch.object(probe.tempfile, "mkdtemp",
                                               lambda *a, **k: str(work)))
            st.enter_context(mock.patch.object(sys, "argv", [
                "run_trip_probe.py", "--write", "--out", name,
                "--corner", corner["process"], "--temp", str(corner["temperature_C"]),
                "--vdda", str(corner["vdda_V"])]))
            st.enter_context(contextlib.redirect_stdout(out))
            st.enter_context(contextlib.redirect_stderr(err))
            rc = probe.main()

        self.assertEqual(rc, 0, err.getvalue())
        saved = here / name
        self.assertTrue(saved.exists(), "--write must save a run whose cross_check disagrees")
        checks = json.loads(saved.read_text())["cross_check"]
        self.assertIsNotNone(checks, "the replayed run is comparable with the grid")
        self.assertEqual(len(checks), 14)
        self.assertEqual([k for k, row in checks.items() if row["match"] is not True], ["flip_up"])
        self.assertIs(checks["flip_up"]["match"], False)
        self.assertEqual((checks["flip_up"]["record"], checks["flip_up"]["probe"]), (0.0, 1.0))


class StaircaseCase(unittest.TestCase):
    """The trip variant's designed input, checked as arithmetic."""

    def setUp(self):
        self.card, self.sched = MR.trip_input_pwl()
        # what the comparator is shown at the phi1 rise of clock n is o2d[n-1]
        self.seen = {}
        prev = 0.0
        for n, _u, _o1, o2 in self.sched:
            self.seen[n] = prev
            prev = o2

    def test_no_decision_is_taken_on_an_exactly_zero_differential(self):
        graded = list(range(MR.TRIP_UP_FIRST, MR.TRIP_UP_LAST + 1)) + \
            list(range(MR.TRIP_DN_FIRST, MR.TRIP_DN_LAST + 1))
        for n in graded:
            self.assertNotEqual(self.seen[n], 0.0, f"clock {n} decides on 0 V")
            self.assertGreaterEqual(abs(self.seen[n]), MR.STEP_V / 2 - 1e-15)

    def test_the_up_sweep_rises_by_one_step_per_clock(self):
        ks = range(MR.TRIP_UP_FIRST, MR.TRIP_UP_LAST + 1)
        for a, b in zip(ks, list(ks)[1:]):
            self.assertAlmostEqual(self.seen[b] - self.seen[a], MR.STEP_V, places=12)

    def test_the_down_sweep_falls_by_one_step_per_clock(self):
        ks = range(MR.TRIP_DN_FIRST, MR.TRIP_DN_LAST + 1)
        for a, b in zip(ks, list(ks)[1:]):
            self.assertAlmostEqual(self.seen[b] - self.seen[a], -MR.STEP_V, places=12)

    def test_both_sweeps_straddle_zero_by_several_steps(self):
        # The designed sweep has to put the expected trip point well inside
        # itself in both directions; whether the CELL delivers that span at a
        # given corner is a separate question the graded rows handle (see
        # make_request.trip_measurements, "Direction checks").
        up = [self.seen[n] for n in range(MR.TRIP_UP_FIRST, MR.TRIP_UP_LAST + 1)]
        dn = [self.seen[n] for n in range(MR.TRIP_DN_FIRST, MR.TRIP_DN_LAST + 1)]
        self.assertGreater(up[-1] - up[0], 0.0)
        self.assertLess(dn[-1] - dn[0], 0.0)
        for seq in (up, dn):
            self.assertLessEqual(min(seq), -3 * MR.STEP_V)
            self.assertGreaterEqual(max(seq), 3 * MR.STEP_V)

    def test_the_sweep_direction_floor_is_a_floor_not_a_span_requirement(self):
        # A corner whose charge transfer collapses (low supply, slow, cold --
        # the corners sim/integrator-settling already records as unsettled)
        # sweeps a much narrower range in much finer steps. That is a finer
        # measurement inside a narrower bracket, not a broken one, so the
        # graded floor must be near the solver's own voltage tolerance rather
        # than anywhere near the designed step.
        trip = {m["name"]: m.get("limits") for m in MR.VARIANTS["trip"]["measurements"]()}
        self.assertEqual(trip["span_up"], {"min": MR.SWEEP_FLOOR_V})
        self.assertEqual(trip["span_dn"], {"max": -MR.SWEEP_FLOOR_V})
        self.assertEqual(trip["step_up"], {"min": MR.SWEEP_FLOOR_V})
        self.assertEqual(trip["step_dn"], {"max": -MR.SWEEP_FLOOR_V})
        self.assertLess(MR.SWEEP_FLOOR_V, MR.STEP_V / 100)
        # bracketing is what the trip points actually rest on
        self.assertEqual(trip["k_up"], {"min": MR.TRIP_UP_FIRST + 1, "max": MR.TRIP_UP_LAST})
        self.assertEqual(trip["k_dn"], {"min": MR.TRIP_DN_FIRST + 1, "max": MR.TRIP_DN_LAST})

    def test_the_input_only_moves_while_the_input_switch_is_open(self):
        # Every PWL breakpoint has to sit inside a phi2, i.e. between the end
        # of one clock's phi1 and the start of the next clock's: the cell
        # samples its input during phi1, so a move inside phi1 would be
        # sampled half-way.
        for tok in self.card[len("pwl("):-1].split()[::2]:
            t = float(tok)
            if t in (0.0, MR.T_END["trip"]):
                continue
            frac = ((t - MR.T0) % MR.TCLK) / MR.TCLK
            self.assertGreater(frac, 0.55, f"breakpoint at {t} is inside phi1")

    def test_every_measurement_name_is_unique_and_carried_into_the_record(self):
        for v in RUNNER.VARIANTS:
            names = [m["name"] for m in MR.VARIANTS[v]["measurements"]()]
            self.assertEqual(len(names), len(set(names)), f"{v}: duplicate names")
            self.assertEqual(RUNNER.keys_for(v), tuple(names))

    def test_the_committed_decks_and_requests_match_their_generator(self):
        # The decks and requests are generated, and their sha256 goes into the
        # record: a hand-edit to either would make the record cite a file that
        # make_request.py no longer produces.
        tmp = pathlib.Path(tempfile.mkdtemp(prefix="test-make-request-"))
        self.addCleanup(lambda: shutil.rmtree(tmp, ignore_errors=True))
        shutil.copy2(HERE / "comparator_decision.cir.tmpl", tmp)
        with mock.patch.object(MR, "HERE", tmp), \
                contextlib.redirect_stdout(io.StringIO()):
            MR.build()
        for v in RUNNER.VARIANTS:
            for name in (f"comparator_decision_{v}.cir", f"request_{v}.json"):
                self.assertEqual((tmp / name).read_bytes(), (HERE / name).read_bytes(),
                                 f"{name} differs from make_request.py's output")

    def test_the_records_trip_pin_resolves_to_the_superseded_request(self):
        # record.json is append-only and pins the request that produced it.
        # #622 regenerated request_trip.json, so the text it was produced from
        # is kept beside it, frozen, for that pin to resolve to -- the
        # repo-wide guard is test_settling_common.RecordRequestPinsResolve.
        # The two differ in nothing but the two flip sentinels.
        record = json.loads((HERE / "record.json").read_text())
        superseded = HERE / "request_trip_pre622.json"
        self.assertEqual(SC.sha256(superseded), record["variants"]["trip"]["request_sha256"])
        was, live = (json.loads(p.read_text()) for p in (superseded, HERE / "request_trip.json"))
        self.assertNotEqual(SC.sha256(HERE / "request_trip.json"),
                            record["variants"]["trip"]["request_sha256"])
        rows = {m["name"]: m for m in live["measurements"]}
        self.assertEqual([m["name"] for m in was["measurements"] if rows[m["name"]] != m],
                         ["tflip_up", "tflip_dn"])
        for k in live:
            if k != "measurements":
                self.assertEqual(live[k], was[k], k)
        for row, last in (("tflip_up", MR.TRIP_UP_LAST), ("tflip_dn", MR.TRIP_DN_LAST)):
            old_end, old_sent = flip_window(next(m["expr"] for m in was["measurements"]
                                                 if m["name"] == row))
            new_end, new_sent = flip_window(rows[row]["expr"])
            self.assertEqual(f"{old_end:.9g}", f"{new_end:.9g}", row)
            self.assertEqual(f"{old_sent:.9g}", f"{MR.tedge(last):.9g}", row)
            self.assertEqual(f"{new_sent:.9g}", f"{new_end:.9g}", row)

    def test_the_graded_rows_are_the_ones_the_record_claims(self):
        loop = {m["name"]: m.get("limits") for m in MR.VARIANTS["loop"]["measurements"]()}
        trip = {m["name"]: m.get("limits") for m in MR.VARIANTS["trip"]["measurements"]()}
        self.assertEqual(loop["tdec_frac"], {"max": 1.0})
        self.assertEqual(loop["n_flip"], {"min": 2})
        self.assertEqual(trip["flip_up"], {"min": 1})
        self.assertEqual(trip["flip_dn"], {"min": 1})
        # kickback is reported, never graded -- no limit is invented for it
        for tag, _sig in MR.KICK_NODES:
            for k in MR.LOOP_KICK_CLKS:
                self.assertIsNone(loop[f"kb_{tag}_{k}"])


# ------------------------------------------------------------------ fixtures

def loop_corner(tdec_frac=0.05, n_flip=6, phi1=97.8e-9, status="pass"):
    c = {"status": status, "diagnostics": [],
         "phi1_width": phi1, "n_flip": n_flip,
         "tdec_frac": tdec_frac, "tdec_worst": tdec_frac * phi1,
         "tcmp_worst": 0.9e-9, "tq_worst": 1.5e-9}
    for k in range(MR.LOOP_FIRST, MR.LOOP_LAST + 1):
        c.update({f"tphi1_{k}": 1e-9, f"vod_{k}": 0.2 if k % 2 else -0.2,
                  f"sgn_{k}": 1 if k % 2 else -1, f"ddpre_{k}": -1.8 if k % 2 else 1.8,
                  f"flip_{k}": 1, f"tdec_{k}": tdec_frac * phi1 if k == 9 else 1e-9,
                  f"tcmp_{k}": 0.8e-9, f"tq_{k}": 1.2e-9})
    for k in MR.LOOP_KICK_CLKS:
        for i, (tag, _s) in enumerate(MR.KICK_NODES):
            c[f"kbref_{tag}_{k}"] = 0.9
            c[f"kb_{tag}_{k}"] = 1e-3 * (i + 1) * (1 + k / 10.0)
    return c


def trip_corner(up=4e-4, dn=-6e-4, step=5e-4, status="pass"):
    c = {"status": status, "diagnostics": [],
         "flip_up": 1, "flip_dn": 1, "tflip_up": 1e-6, "tflip_dn": 2e-6,
         "k_up": 8, "k_dn": 18, "t_up": 1e-6, "t_dn": 2e-6,
         "v_trip_up": up, "v_trip_dn": dn,
         "v_prev_up": None if up is None else up - step,
         "v_prev_dn": None if dn is None else dn + step,
         "step_up": step, "step_dn": -step,
         "tphi1_up": 1e-9, "tphi1_dn": 1e-9, "tdec_up": 8e-9, "tdec_dn": 7e-9,
         "span_up": 4e-3, "span_dn": -4.5e-3,
         "vos_V": None if up is None else -0.5 * (up + dn),
         "hyst_V": None if up is None else up - dn,
         "phi1_width": 97.8e-9}
    return c


def grid(make, n=GRID_POINTS, **kw):
    return {cid: make(**kw) for cid in CORNER_IDS[:n]}


def report(status="pass", job="klt-sim-0001"):
    return {"status": status,
            "environment": {"engine_version": "ngspice-47", "engine_host": "fleet-node-1",
                            "remote": {"job_id": job}}}


# ------------------------------------------------------------- record gating

class RunnerCase(unittest.TestCase):
    maxDiff = None

    def setUp(self):
        self.tmp = pathlib.Path(tempfile.mkdtemp(prefix="test-run-decision-"))
        self.addCleanup(lambda: shutil.rmtree(self.tmp, ignore_errors=True))
        self.here = self.tmp / "bench"
        self.here.mkdir()
        for v in RUNNER.VARIANTS:                       # real inputs: real shas()
            for name in (f"request_{v}.json", f"comparator_decision_{v}.cir"):
                (self.here / name).write_bytes((HERE / name).read_bytes())
        for p, val in (("HERE", self.here), ("PARTIALS", self.here / ".partials"),
                       ("ARTIFACTS", self.here / ".artifacts")):
            self.enterContext(mock.patch.object(RUNNER, p, val))
        # main() mkdtemp()s a scratch directory per invocation; keep those
        # inside this test's own tree so a test run leaves nothing in /tmp.
        self.enterContext(mock.patch.dict(os.environ, {"TMPDIR": str(self.tmp)}))
        self.enterContext(mock.patch.object(RUNNER, "klt_version", rtc.fake_klt_version))
        self.enterContext(mock.patch.object(
            RUNNER, "require_pinned_stamp",
            lambda pin, root: (pathlib.Path("/pdk"),
                               json.loads((RUNNER.REPO / "sim/pdk.json").read_text())
                               ["sources_stamp"])))

    def run_main(self, corners, argv=(), status="pass"):
        """main() with run_klt returning `corners[variant]`; returns (rc, out)."""
        def fake(request_path, probe, tmpdir, tag, **kw):
            if corners.get(tag) is None:
                return None
            return report(status), corners[tag]
        buf = io.StringIO()
        with mock.patch.object(RUNNER, "run_klt", fake), \
                mock.patch.object(sys, "argv", ["run_decision.py", *argv]), \
                contextlib.redirect_stdout(buf), \
                contextlib.redirect_stderr(buf):
            try:
                rc = RUNNER.main()
            except SystemExit as e:      # the shared pin gate sys.exit(2)s
                rc = e.code
        return rc, buf.getvalue()

    def test_a_full_grid_writes_a_record_with_the_derived_quantities(self):
        rc, out = self.run_main({"loop": grid(loop_corner), "trip": grid(trip_corner)},
                                ["--record"])
        self.assertEqual(rc, 0, out)
        rec = json.loads((self.here / "record.json").read_text())
        self.assertIn("simulated", rec["result_kind"])
        self.assertNotIn("measured", rec["result_kind"].split("Not measured")[0])
        self.assertEqual(rec["pdk_pin"]["open_pdks_revision"],
                         json.loads((RUNNER.REPO / "sim/pdk.json").read_text())
                         ["open_pdks_revision"])
        self.assertEqual(set(rec["netlist_sha256"]), {
            "design/modulator/modulator.spice",
            "design/modulator/comparator/comparator.spice",
            "design/modulator/comparator/comparator_core.spice",
            "design/ota/ota_fd.spice"})
        self.assertEqual(rec["variants"]["loop"]["remote"], {"job_id": "klt-sim-0001"})
        self.assertEqual(rec["batch_job_ids"],
                         {"loop": ["klt-sim-0001"], "trip": ["klt-sim-0001"]})
        d = rec["derived"]
        self.assertAlmostEqual(d["comparator_offset"]["V"], 1e-4)
        self.assertAlmostEqual(d["comparator_offset"]["FS"], 1e-4 / 1.2)
        self.assertAlmostEqual(d["comparator_hysteresis"]["V"], 1e-3)
        self.assertAlmostEqual(d["comparator_hysteresis"]["FS"], 1e-3 / 1.2)
        # the bound travels with the headline number, not just in the note
        self.assertAlmostEqual(d["comparator_offset"]["half_width_V"], 2.5e-4)
        self.assertEqual(d["comparator_hysteresis"]["lower_bound_V"], 0.0)
        self.assertIn("upper bound", d["comparator_hysteresis"]["is"])
        self.assertEqual(d["model_b_units"]["resolution_V"], 5e-4)
        self.assertIn("UPPER BOUND", d["model_b_units"]["what_these_numbers_are"])
        a_corner = d["per_corner"]["tt/1.620V/-40C"]
        self.assertAlmostEqual(a_corner["quantization"]["offset_half_width_V"], 2.5e-4)
        self.assertEqual(a_corner["bracket_margin_clocks"],
                         {"up": min(8 - MR.TRIP_UP_FIRST, MR.TRIP_UP_LAST - 8),
                          "dn": min(18 - MR.TRIP_DN_FIRST, MR.TRIP_DN_LAST - 18)})
        self.assertEqual(len(d["per_corner"]), GRID_POINTS)
        self.assertEqual(d["decision_time"]["limit_s"], 97.8e-9)
        self.assertAlmostEqual(d["decision_time"]["smallest_differential_decided_V"], 0.2)
        # the intermediate crossings come from the same clock as the worst
        # delay, not from whichever clock happened to be worst for each
        at = d["decision_time"]["at_the_worst_clock"]
        self.assertEqual(at["clock"], 9)
        self.assertEqual(at["t_to_dp_dn_s"], d["decision_time"]["t_decision_to_dp_dn_s"])
        self.assertEqual(at["t_to_comparator_outputs_s"], 0.8e-9)
        self.assertEqual(at["t_to_sr_latch_s"], 1.2e-9)
        self.assertEqual(d["decision_time"]["worst_over_all_graded_clocks"],
                         {"t_to_comparator_outputs_s": 0.9e-9, "t_to_sr_latch_s": 1.5e-9})
        self.assertEqual(d["kickback"]["corner"], d["decision_time"]["corner"])
        kb = d["kickback"]["nodes"]
        # every sampled clock is kept, with the differential it saw, so the
        # common-mode / differential split can be checked from the record
        self.assertEqual(set(kb["by_clock"]), {str(k) for k in MR.LOOP_KICK_CLKS})
        for k in MR.LOOP_KICK_CLKS:
            row = kb["by_clock"][str(k)]
            self.assertIn("differential_at_this_clock_V", row)
            for tag, _s in MR.KICK_NODES:
                self.assertIsNotNone(row[tag]["peak_deviation_V"])
                self.assertIsNotNone(row[tag]["held_value_V"])
            self.assertAlmostEqual(kb[f"worst_o2p_V"],
                                   max(loop_corner()[f"kb_o2p_{j}"]
                                       for j in MR.LOOP_KICK_CLKS))

    def test_job_ids_are_listed_whether_or_not_the_request_was_sharded(self):
        # The ceiling splitter turns one job into N shards; the record has to
        # name every machine either way.
        self.assertEqual(RUNNER.job_ids({"remote": {"job_id": "klt-sim-a"}}), ["klt-sim-a"])
        self.assertEqual(
            RUNNER.job_ids({"remote": {"fleet": [{"job_id": "klt-sim-a"},
                                                 {"job_id": "klt-sim-b"}]}}),
            ["klt-sim-a", "klt-sim-b"])
        self.assertEqual(RUNNER.job_ids({"remote": None}), [])
        self.assertEqual(RUNNER.job_ids({}), [])

    def test_the_binding_decision_corner_is_the_worst_fraction(self):
        loop = grid(loop_corner)
        loop["ss/1.620V/-40C"] = loop_corner(tdec_frac=0.42)
        rc, out = self.run_main({"loop": loop, "trip": grid(trip_corner)}, ["--record"])
        self.assertEqual(rc, 0, out)
        d = json.loads((self.here / "record.json").read_text())["derived"]
        self.assertEqual(d["decision_time"]["corner"], "ss/1.620V/-40C")
        self.assertEqual(d["decision_time"]["process"], "ss")
        self.assertEqual(d["decision_time"]["temperature_C"], -40.0)
        self.assertEqual(d["decision_time"]["vdda_V"], 1.62)

    def test_a_comparator_that_never_resolves_is_a_failure_carrying_a_number(self):
        # The deck saturates tdec at the search-window length rather than
        # leaving it unmeasured, so this corner is `fail` WITH a value -- not
        # an absent measurement that the admission gate would reject as
        # "nothing was simulated there".
        loop = grid(loop_corner)
        stuck = loop_corner(tdec_frac=MR.W_DEC / 97.8e-9, status="fail")
        loop["ss/1.620V/-40C"] = stuck
        rc, out = self.run_main({"loop": loop, "trip": grid(trip_corner)},
                                ["--record"], status="fail")
        self.assertEqual(rc, 1, out)                      # a failing record
        rec = json.loads((self.here / "record.json").read_text())
        self.assertFalse(rec["pass"])
        self.assertEqual(rec["derived"]["decision_time"]["corner"], "ss/1.620V/-40C")
        self.assertGreater(rec["derived"]["decision_time"]["fraction_of_limit"], 1.0)
        self.assertIsNotNone(rec["derived"]["decision_time"]["t_decision_to_dp_dn_s"])

    def test_an_unbracketed_corner_sets_no_headline_and_is_named(self):
        trip = grid(trip_corner)
        # a corner that never flipped up, but whose sentinel-derived numbers
        # are the largest on the grid: without the gate it would be published
        # as the binding offset corner
        bad = trip_corner(up=-5e-3, dn=-5e-3)
        bad["flip_up"] = 0.0
        trip["sf/1.620V/-40C"] = bad
        rc, out = self.run_main({"loop": grid(loop_corner), "trip": trip},
                                ["--record"], status="fail")
        self.assertEqual(rc, 1, out)
        d = json.loads((self.here / "record.json").read_text())["derived"]
        self.assertEqual(d["corners_without_a_bracketed_trip"], ["sf/1.620V/-40C"])
        self.assertEqual(d["bracketed_corner_count"], GRID_POINTS - 1)
        self.assertNotEqual(d["comparator_offset"]["binding_corner"], "sf/1.620V/-40C")
        self.assertFalse(d["per_corner"]["sf/1.620V/-40C"]["bracketed"])
        # ... but its raw numbers are still in the record
        self.assertEqual(d["per_corner"]["sf/1.620V/-40C"]["v_trip_up_V"], -5e-3)

    def test_a_corner_failing_all_three_bracket_grounds_sets_no_headline(self):
        # The issue-150 corner fails not only flip_up: its k_dn sits a full
        # clock below the falling window and its step_dn carries the rising
        # step's sign -- all three downstream of one never-high decision.
        # Excluded all the same, named with its grounds, and 44/45 is still
        # a failing record.
        trip = grid(trip_corner)
        bad = trip_corner(up=-1.4096e-3, dn=-1.4096e-3, step=576.439e-6)
        bad.update({"flip_up": 0.0, "flip_dn": 1.0, "k_up": 12, "k_dn": 12,
                    "step_dn": 576.439e-6,
                    "span_up": 5.499276e-3, "span_dn": -1.505453e-3})
        trip["sf/1.620V/-40C"] = bad
        rc, out = self.run_main({"loop": grid(loop_corner), "trip": trip},
                                ["--record"], status="fail")
        self.assertEqual(rc, 1, out)
        rec = json.loads((self.here / "record.json").read_text())
        self.assertFalse(rec["pass"])
        d = rec["derived"]
        self.assertEqual(d["corners_without_a_bracketed_trip"], ["sf/1.620V/-40C"])
        self.assertEqual(d["bracketed_corner_count"], GRID_POINTS - 1)
        pc = d["per_corner"]["sf/1.620V/-40C"]
        self.assertFalse(pc["bracketed"])
        self.assertEqual(pc["bracket_failures"], ["flip_up", "k_dn", "step_dn"])
        self.assertEqual(d["unbracketed_corner_dispositions"],
                         {"sf/1.620V/-40C": {
                             "bracket_failures": ["flip_up", "k_dn", "step_dn"],
                             "disposition": "spec/decisions/DR-012-comparator-trip-bracketing.md",
                             "probe": "sim/comparator-decision/trip-probe-i150.json"}})
        self.assertEqual(list(d["unbracketed_corner_dispositions"]["sf/1.620V/-40C"]),
                         ["bracket_failures", "disposition", "probe"])
        self.assertNotEqual(d["comparator_offset"]["binding_corner"],
                            "sf/1.620V/-40C")
        self.assertNotEqual(d["comparator_hysteresis"]["binding_corner"],
                            "sf/1.620V/-40C")

    def test_a_margin_zero_corner_brackets_and_can_set_the_headline(self):
        # Bracketed only by the sweep's own edge is still bracketed: the gate
        # is k strictly inside [first+1, last], and margin 0 is a legal
        # answer -- it must not be excluded for sitting on the boundary.
        trip = grid(trip_corner)
        edge = trip_corner()
        edge.update({"k_up": MR.TRIP_UP_LAST, "k_dn": MR.TRIP_DN_LAST})
        trip["ss/1.620V/-40C"] = edge
        rc, out = self.run_main({"loop": grid(loop_corner), "trip": trip},
                                ["--record"])
        self.assertEqual(rc, 0, out)
        d = json.loads((self.here / "record.json").read_text())["derived"]
        self.assertTrue(d["per_corner"]["ss/1.620V/-40C"]["bracketed"])
        self.assertEqual(d["bracketed_corner_count"], GRID_POINTS)
        self.assertEqual(d["per_corner"]["ss/1.620V/-40C"]["bracket_margin_clocks"],
                         {"up": 0, "dn": 0})

    def test_pass_is_reported_per_claim_as_well_as_overall(self):
        loop = grid(loop_corner)
        rc, out = self.run_main({"loop": loop, "trip": grid(trip_corner)}, ["--record"])
        self.assertEqual(rc, 0, out)
        rec = json.loads((self.here / "record.json").read_text())
        pbc = rec["pass_by_claim"]
        self.assertTrue(pbc["decision_time_fits_the_delivered_phi1"]["pass"])
        self.assertEqual(pbc["decision_time_fits_the_delivered_phi1"]["corners_graded"],
                         GRID_POINTS)
        self.assertEqual(
            pbc["trip_points_bracketed_so_offset_and_hysteresis_are_bounded"]
               ["corners_bracketed"], GRID_POINTS)

    def test_the_trip_criterion_names_no_span_the_gate_does_not_enforce(self):
        # the committed record's pass_criterion claimed "the sweep spans at
        # least +/-3.5 mV"; bracketed() enforces direction plus a
        # SWEEP_FLOOR_V floor and no magnitude, and the generated prose must
        # say exactly that -- reintroducing the mV span claim fails here
        rc, out = self.run_main({"loop": grid(loop_corner), "trip": grid(trip_corner)},
                                ["--record"])
        self.assertEqual(rc, 0, out)
        crit = json.loads((self.here / "record.json").read_text())["pass_criterion"]
        trip = crit.split("trip:", 1)[1].split("Kickback", 1)[0]
        self.assertIn(f"{MR.SWEEP_FLOOR_V * 1e6:g} uV", trip)   # threshold from the constant
        self.assertIn("at least", trip)      # a move of exactly the floor is a move
        self.assertIn("direction floor", trip)
        self.assertNotIn("mV", trip)         # no span magnitude is gated
        # the loop and kickback clauses of the same string are untouched
        self.assertTrue(crit.startswith(
            "loop: tdec_frac <= 1 at every corner, i.e. the worst delay from the "
            "phi1 rise to dp/dn carrying the new decision fits inside the phi1 high "
            "time that corner actually delivers; plus n_flip >= 2 so a corner that "
            "never changed dp/dn cannot pass with no evidence. trip:"))
        self.assertTrue(crit.endswith(
            "Kickback is reported, never graded: this repo has no kickback limit "
            "of its own and none is invented here."))

    def test_the_trip_criterion_threshold_is_derived_not_retyped(self):
        # change the constant, regenerate: the prose follows it, so criterion
        # and gate cannot drift apart the way the "+/-3.5 mV" wording did
        with mock.patch.object(MR, "SWEEP_FLOOR_V", 3e-6):
            rc, out = self.run_main({"loop": grid(loop_corner), "trip": grid(trip_corner)},
                                    ["--record"])
        self.assertEqual(rc, 0, out)
        crit = json.loads((self.here / "record.json").read_text())["pass_criterion"]
        trip = crit.split("trip:", 1)[1].split("Kickback", 1)[0]
        self.assertIn("3 uV", trip)
        self.assertNotIn("2 uV", trip)

    def test_a_partial_grid_writes_no_record(self):
        rc, out = self.run_main({"loop": grid(loop_corner, n=44),
                                 "trip": grid(trip_corner)}, ["--record"])
        self.assertEqual(rc, 1)
        self.assertIn("REFUSE", out)
        self.assertFalse((self.here / "record.json").exists())

    def test_an_absent_admission_measurement_writes_no_record(self):
        trip = grid(trip_corner)
        trip["tt/1.800V/27C"]["v_trip_up"] = None
        rc, out = self.run_main({"loop": grid(loop_corner), "trip": trip}, ["--record"])
        self.assertEqual(rc, 1)
        self.assertIn("REFUSE", out)
        self.assertIn("v_trip_up", out)
        self.assertFalse((self.here / "record.json").exists())

    def test_a_lost_shard_result_is_reported_but_never_cached(self):
        # A fleet shard that never gets capacity comes back as one valueless
        # `error` entry per corner, so the grid is complete but empty there.
        # That is a legitimate thing to re-run and an illegitimate thing to
        # cache: a later invocation that did not ask for this variant would
        # otherwise reuse it and keep refusing for a reason it cannot see.
        loop = grid(loop_corner)
        for cid in list(loop)[:8]:
            loop[cid] = {"status": "error", "diagnostics": ["lost_shard"],
                         **{k: None for k in RUNNER.keys_for("loop")}}
        rc, out = self.run_main({"loop": loop, "trip": grid(trip_corner)},
                                ["--record"], status="error")
        self.assertEqual(rc, 1)
        self.assertIn("lost_shard", out)
        self.assertFalse((self.here / ".partials/loop.json").exists())
        self.assertTrue((self.here / ".partials/trip.json").exists())
        self.assertFalse((self.here / "record.json").exists())

    def test_a_failed_submit_is_never_served_from_partials(self):
        # Pin the sibling benches' rule (#94): a variant asked for in THIS
        # invocation whose submit fails is a refusal, not a reused partial.
        rc, _ = self.run_main({"loop": grid(loop_corner), "trip": grid(trip_corner)})
        self.assertEqual(rc, 0)
        self.assertTrue((self.here / ".partials/loop.json").exists())
        rc, out = self.run_main({"loop": None, "trip": grid(trip_corner)},
                                ["--variant", "loop", "--record"])
        self.assertEqual(rc, 1)
        self.assertIn("no result for loop", out)
        self.assertFalse((self.here / "record.json").exists())

    def test_a_variant_not_asked_for_is_reused_from_partials(self):
        rc, _ = self.run_main({"loop": grid(loop_corner), "trip": grid(trip_corner)})
        self.assertEqual(rc, 0)
        rc, out = self.run_main({"loop": None, "trip": grid(trip_corner)},
                                ["--variant", "trip", "--record"])
        self.assertEqual(rc, 0, out)
        self.assertIn("reusing .partials/loop.json", out)
        self.assertTrue((self.here / "record.json").exists())

    def test_records_are_append_only(self):
        rc, _ = self.run_main({"loop": grid(loop_corner), "trip": grid(trip_corner)},
                              ["--record"])
        self.assertEqual(rc, 0)
        rc, out = self.run_main({"loop": grid(loop_corner), "trip": grid(trip_corner)},
                                ["--record"])
        self.assertEqual(rc, 2)
        self.assertIn("append-only", out)

    def test_resume_without_a_work_directory_is_refused(self):
        # --resume matches a previous run by its shard map and checkpoint,
        # which live in the work directory; without one there is nothing to
        # resume from and klt would re-run the whole grid instead.
        rc, out = self.run_main({"loop": grid(loop_corner), "trip": grid(trip_corner)},
                                ["--resume", "--record"])
        self.assertEqual(rc, 2)
        self.assertIn("REFUSE", out)
        self.assertFalse((self.here / "record.json").exists())

    def test_work_and_resume_reach_the_klt_runner(self):
        seen = {}

        def fake(request_path, probe, tmpdir, tag, **kw):
            seen[tag] = kw
            return report(), grid(loop_corner if tag == "loop" else trip_corner)

        work = self.tmp / "work-dir"
        with mock.patch.object(RUNNER, "run_klt", fake), \
                mock.patch.object(sys, "argv",
                                  ["run_decision.py", "--work", str(work), "--resume"]), \
                contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(io.StringIO()):
            RUNNER.main()
        for v in RUNNER.VARIANTS:
            self.assertEqual(seen[v]["outdir"], work / f"out-{v}")
            self.assertTrue(seen[v]["resume"])

    def test_a_pdk_other_than_the_pin_is_refused_before_anything_runs(self):
        # Drive the real shared gate, not the setUp fake: require_pinned_stamp
        # itself, with only its pdk_stamp lookup patched to a wrong stamp.
        with mock.patch.object(RUNNER, "require_pinned_stamp", SC.require_pinned_stamp), \
                mock.patch.object(SC, "pdk_stamp",
                                  lambda variant, root: (pathlib.Path("/pdk"), "open_pdks deadbeef")):
            rc, out = self.run_main({"loop": grid(loop_corner), "trip": grid(trip_corner)},
                                    ["--record"])
        self.assertEqual(rc, 2)
        self.assertIn("REFUSE", out)


if __name__ == "__main__":
    unittest.main()
