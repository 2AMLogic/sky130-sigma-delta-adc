"""Fixture tests for the assembled noise bench. Run:
python3 -I -m unittest discover -s sim/modulator-noise -p 'test_*.py'

No fleet, no ngspice, no klt: the loop weights, the folding arithmetic, the
contributor grouping and the per-corner grade are checked on hand-built
measurement entries, and the committed record-i143.json the last class reads.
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
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
import loop_model as lm
import make_request as mk
import run_noise as rn
import settling_common as sc

PROCESS = ("tt", "ss", "ff", "sf", "fs")
VDDA = ("1.620V", "1.800V", "1.980V")
TEMP = ("-40C", "27C", "125C")
CORNER_IDS = tuple(f"{p}/{v}/{t}" for p in PROCESS for v in VDDA for t in TEMP)
SLOPE = 0.85                    # the 1/f exponent the hand-built spectra follow


def entry(value, **extra):
    e = {"name": "", "value": value, "status": "pass", "margin": None}
    e.update(extra)
    return e


def leaf(name, rms, mech="flicker"):
    return {"name": name, "value": rms, "mechanism": mech}


def noise_side(name, residual=0.0):
    return {"mechanism": "flicker" if name.startswith("fl") else "thermal", "total": 1.0,
            "unclassified": 0.0, "residual_relative": residual, "unclassified_suffixes": []}


_XMB1 = "m.xmod.xi{}.xota.xmb1.msky130_fd_pr__nfet_01v8.{}"


def q_measurements(scale=1.0, xmb1_fl=1e-21, xmb1_th=1e-15, residual=0.0):
    """One corner's noise measurements as run_noise.extract hands them on.

    Band values are variances at the Ci probe and the flicker spots follow a
    1/f^0.85 law normalised to integrate to `fl_grade` over the band; the
    thermal spots are flat. `scale` multiplies every variance.
    """
    fl_grade, fl_fold, th_bb, th_fold = (scale * v for v in (2.8e-9, 3.0e-9, 9.0e-12, 1.4e-8))
    # S(f) = dens0^2 * (f/f0)^-SLOPE: normalised by its closed-form integral
    raw = mk.F0_HZ ** SLOPE * (mk.BW_HZ ** (1 - SLOPE) - mk.F0_HZ ** (1 - SLOPE)) / (1 - SLOPE)
    dens0 = math.sqrt(fl_grade / raw)
    th_flat = math.sqrt(th_bb / (mk.BW_HZ - mk.F0_HZ))
    contributors = {
        "fl_grade": [leaf(_XMB1.format(1, "1overf"), math.sqrt(xmb1_fl * scale)),
                     leaf("m.xmod.xi1.xota.xm1.msky130_fd_pr__nfet_01v8.1overf", math.sqrt(fl_grade * 0.28)),
                     leaf("m.xmod.xi1.xsti_p.msky130_fd_pr__nfet_01v8_lvt.1overf", 1e-18),
                     leaf(_XMB1.format(2, "1overf"), math.sqrt(xmb1_fl * scale))],
        "fl_fold": [leaf(_XMB1.format(1, "1overf"), 1e-15 if xmb1_fl else 0.0),
                    leaf("m.xmod.xi1.xota.xm1.msky130_fd_pr__nfet_01v8.1overf", math.sqrt(fl_fold))],
        "th_fold": [leaf("m.xmod.xi1.xota.xm1.msky130_fd_pr__nfet_01v8.id", math.sqrt(th_fold * 0.9), "thermal"),
                    leaf("m.xmod.xi1.xsti_p.msky130_fd_pr__nfet_01v8_lvt.id", math.sqrt(th_fold * 0.1), "thermal"),
                    leaf(_XMB1.format(1, "id"), math.sqrt(xmb1_th * scale), "thermal")],
    }
    m = {
        "nz_tot": entry(math.sqrt(fl_grade + fl_fold + 1e-8 + th_bb + th_fold)),
        "nz_bb": entry(math.sqrt(fl_grade * 1.02 + th_bb)),
        "nz_audio": entry(math.sqrt(fl_grade * 0.82 + th_bb)),
        "nz_grade": entry(math.sqrt(fl_grade + th_bb * 0.98)),
        "nz_sub": entry(math.sqrt(1e-8 * scale)),
        "nz_fold": entry(math.sqrt(fl_fold + th_fold)),
        "nz_rms_trunc1": entry(1.0), "nz_rms_trunc2": entry(0.99),
        "trunc_vs_total_rms_rel": entry(0.01),
        "nz_dens_100meg": entry(1e-9), "nz_dens_top": entry(1e-11),
        "nz_total_native": entry(1.0), "total_vs_native_rel": entry(1e-3),
        "fl_grade": entry(math.sqrt(fl_grade), noise=dict(noise_side("fl_grade", residual), contributors=contributors["fl_grade"])),
        "fl_bb": entry(math.sqrt(fl_grade * 1.02)),
        "fl_sub": entry(math.sqrt(4e-9 * scale)),
        "fl_fold": entry(math.sqrt(fl_fold), noise=dict(noise_side("fl_fold"), contributors=contributors["fl_fold"])),
        "th_bb": entry(math.sqrt(th_bb)),
        "th_sub": entry(math.sqrt(1e-9 * scale)),
        "th_fold": entry(math.sqrt(th_fold), noise=dict(noise_side("th_fold"), contributors=contributors["th_fold"])),
    }
    for i, hz in enumerate(mk.SPOT_HZ, 1):
        m[f"fl_d{i:02d}"] = entry(dens0 * (hz / mk.F0_HZ) ** (-SLOPE / 2))
        m[f"th_d{i:02d}"] = entry(th_flat)
    return m


def crossing(times):
    return entry(len(times), crossings={"times": list(times), "truncated": False})


def clk_measurements(half_width=96.4e-9, cond_width=96.3e-9, p_ana=4.6e-4):
    rises = [1e-6 + i * mk.TPER for i in (0, 1, 2)]
    return {
        "x_phi2_half_rise": crossing(rises),
        "x_phi2_half_fall": crossing([t + half_width for t in rises]),
        "x_phi2_cond_rise": crossing(rises),
        "x_phi2_cond_fall": crossing([t + cond_width for t in rises]),
        "p_ana": entry(p_ana, cycle_mean={"t_start": 1e-6, "t_end": 1.4e-6, "cycles_used": 2}),
        "vdda_v": entry(1.8),
    }


K = 0.4997116457475531
REF = 1.0 / K ** 2


def graded(q1=None, q2=None, pole=1.0, clk=None):
    return rn.grade(q1 or q_measurements(), q2 or q_measurements(), clk or clk_measurements(),
                    K, K, pole, 1.0 / K)


class LoopWeights(unittest.TestCase):
    def test_the_first_stage_reaches_the_output_through_the_stf(self):
        self.assertAlmostEqual(abs(lm.stf(1.0, 0.5, 0.5)) ** 2, 1.0, places=9)
        self.assertAlmostEqual(abs(lm.stf(lm.BW_HZ, 0.5, 0.5)) ** 2, 1.0036, places=4)   # a 0.016 dB peak

    def test_the_second_stage_is_differentiated_once(self):
        # one reference point: the runner applies 1/k1 once, so weight() adds |(z-p)/k2|^2
        # (not |(z-p)/(k1*k2)|^2, which would count 1/k1 twice: 4x at k1 = 0.5)
        z = lm._z(lm.BW_HZ)
        want = abs((z - 1.0) / 0.5) ** 2 * lm.decimator_power(lm.BW_HZ)
        self.assertAlmostEqual(lm.weight(lm.BW_HZ, 2, 0.5, 0.5), want, places=9)
        self.assertAlmostEqual(lm.weight(lm.BW_HZ, 2, 0.5, 0.5), 2.4e-3, delta=2e-5)
        ratio = lm.weight(lm.BW_HZ, 2, 0.5, 0.5) / lm.weight(lm.F0_HZ, 2, 0.5, 0.5)
        self.assertAlmostEqual(ratio, (lm.BW_HZ / lm.F0_HZ) ** 2, delta=ratio * 1e-2)   # the decimator's 0.04 dB ripple
        self.assertAlmostEqual(10 * math.log10(ratio), 84.3, delta=0.1)

    def test_each_path_is_tested_against_the_recurrence_with_a_unit_increment(self):
        """Drive the recurrence with a unit raw increment into each stage and compare the
        steady-state output with the input-equivalent gain times the STF."""
        k1 = k2 = 0.49971165
        p = 0.9982
        for f in (1.0e3, lm.BW_HZ):
            z = lm._z(f)
            d = lm._denominator(z, k1, k2, p)
            out1, out2 = k2 / d, (z - p) / d                 # raw increment -> output
            self.assertAlmostEqual(abs(out1 / lm.stf(f, k1, k2, p) - lm.input_equivalent_gain(f, 1, k1, k2, p)), 0,
                                   delta=1e-9)
            self.assertAlmostEqual(abs(out2 / lm.stf(f, k1, k2, p) - lm.input_equivalent_gain(f, 2, k1, k2, p)), 0,
                                   delta=1e-9)
            # weight() on top of the 1/k1 referral is exactly the input-equivalent power
            for st in (1, 2):
                g = abs(lm.input_equivalent_gain(f, st, k1, k2, p)) ** 2
                self.assertAlmostEqual(lm.weight(f, st, k1, k2, p) / lm.decimator_power(f), g * k1 ** 2,
                                       delta=g * 1e-12)

    def test_the_decimator_response_is_applied_not_assumed_unity(self):
        db = [10 * math.log10(lm.decimator_power(f)) for f in (1.0, 5e3, 1e4, 1.5e4, lm.BW_HZ)]
        self.assertTrue(all(abs(x) < 0.03 for x in db))
        self.assertTrue(any(abs(x) > 1e-4 for x in db))
        self.assertAlmostEqual(lm.decimator_power(0.0), 1.0, places=3)

    def test_the_fold_factor_and_the_aperture_mixture_bound(self):
        self.assertAlmostEqual(lm.fold_upper_factor(), lm.FS_HZ / (lm.NYQ_HZ - lm.BW_HZ))
        self.assertAlmostEqual(lm.fold_upper_factor(), 2.0157, places=3)
        # the reviewer's counterexample: 97 % at 4 ns + 3 % at 150 ns infers ~8.9 ns and at 96 ns
        # leaves 0.834 % un-built; the mixture bound must contain it (the single pole does not)
        exact = 0.97 * math.exp(-2 * 96e-9 / 4e-9) + 0.03 * math.exp(-2 * 96e-9 / 150e-9)
        tau = 0.97 * 4e-9 + 0.03 * 150e-9              # S0 / (4 P): the mean time constant
        self.assertGreater(exact, 8e-3)
        self.assertLess(lm.aperture_over_count(96e-9, tau), 1e-3)
        self.assertGreaterEqual(lm.aperture_over_count_mixture_bound(96e-9, tau), exact)
        self.assertIsNone(lm.aperture_over_count_mixture_bound(None, 1e-9))

    def test_a_leaky_integrator_lifts_the_second_stage_floor(self):
        p = lm.leak_pole(550.0)
        self.assertAlmostEqual(p, 550.0 / 551.0)
        self.assertGreater(lm.weight(lm.F0_HZ, 2, 0.5, 0.5, p), lm.weight(lm.F0_HZ, 2, 0.5, 0.5) * 1e4)
        self.assertLess(abs(lm.stf(lm.F0_HZ, 0.5, 0.5, p)) ** 2, 1.0)
        self.assertEqual(lm.leak_pole(None), 1.0)
        self.assertEqual(lm.leak_pole(0), 1.0)

    def test_a_white_folded_increment_lands_at_one_over_osr_through_a_flat_weight(self):
        self.assertAlmostEqual(lm.white_shaped(3.0e-9, 1, 0.5, 0.5), 3.0e-9 / 128, delta=3.0e-9 / 128 * 2e-3)

    def test_a_white_second_stage_increment_is_shaped_not_divided_by_osr(self):
        w = lm.white_shaped(3.0e-9, 2, 0.5, 0.5)
        self.assertGreater(w, 3.0e-9 * 1e-6)
        self.assertLess(w, 3.0e-9 / 128)

    def test_ten_spots_reproduce_a_power_law_integral_and_the_weight_scales_it(self):
        pts = [(hz, 1e-5 * (hz / lm.F0_HZ) ** (-SLOPE / 2)) for hz in mk.SPOT_HZ]
        exact = 1e-10 * lm.F0_HZ ** SLOPE * (lm.BW_HZ ** (1 - SLOPE) - lm.F0_HZ ** (1 - SLOPE)) / (1 - SLOPE)
        _shaped, closure = lm.shaped(pts, exact, 2, 0.5, 0.5)
        self.assertLess(abs(closure), 2e-3)             # the spot interpolation of the pure power law
        flat, _ = lm.shaped([(lm.F0_HZ, 1.0), (lm.BW_HZ, 1.0)], 2.0e-12, 1, 0.5, 0.5)
        self.assertAlmostEqual(flat, 2.0e-12, delta=2.0e-12 * 3e-3)   # the STF peak at 20 kHz

    def test_nothing_is_integrated_from_nothing(self):
        self.assertEqual(lm.shaped([(1.0, 1.0), (2.0, 1.0)], 0.0, 1, 0.5, 0.5), (None, None))

    def test_the_aperture_over_count(self):
        self.assertAlmostEqual(lm.aperture_over_count(1e-9, 1e-9), math.exp(-2.0))
        self.assertEqual(lm.aperture_over_count(1e-9, 1e-12), 0.0)
        self.assertLess(lm.aperture_over_count(96e-9, 24e-9), 1e-3)
        self.assertIsNone(lm.aperture_over_count(None, 1e-9))


class RunnerArithmetic(unittest.TestCase):
    def test_drawn_ratio_requires_both_geometries(self):
        with tempfile.TemporaryDirectory() as td:
            cell = pathlib.Path(td) / "integrator.spice"
            for present, missing in (("Csi", "Ci"), ("Ci", "Csi")):
                with self.subTest(missing=missing):
                    cell.write_text(f"X{present}_n a b sky130_fd_pr__cap_mim_m3_1 W=20 L=10\n")
                    with self.assertRaises(KeyError) as exc:
                        rn.drawn_ratio(cell)
                    self.assertEqual(exc.exception.args, (missing,))

    def test_the_drawn_ratio_is_the_first_stage_bench_s(self):
        self.assertAlmostEqual(rn.drawn_ratio(), K, delta=1e-12)
        rec = json.loads((HERE.parent / "integrator-noise" / "record-i456.json").read_text())
        self.assertAlmostEqual(rn.drawn_ratio(), rec["drawn_capacitors"]["drawn_ratio_cs_over_ci"], delta=1e-12)

    def test_extract_keeps_the_noise_and_crossing_siblings(self):
        rep = {"corners": [{"corner_id": "a", "status": "pass", "diagnostics": [],
                            "measurements": [entry(1.0, name="x", noise={"residual_relative": 0.0}),
                                             entry(2.0, name="y", crossings={"times": [1e-6]})]}]}
        got = rn.extract(rep)["a"]["m"]
        self.assertEqual(got["x"]["noise"], {"residual_relative": 0.0})
        self.assertEqual(got["y"]["crossings"]["times"], [1e-6])

    def test_pulses_pair_each_rise_with_the_next_fall(self):
        self.assertEqual(rn.pulses([1.0, 10.0], [2.0, 11.0, 20.0]), [1.0, 1.0])
        self.assertEqual(rn.pulses([1.0], []), [])
        self.assertEqual(rn.pulses([5.0], [2.0]), [])

    def test_leaves_are_grouped_and_the_shared_bias_diodes_named(self):
        self.assertEqual(rn.leaf_group("m.xmod.xi1.xota.xm1.msky130_fd_pr__nfet_01v8.1overf"), "ota1")
        self.assertEqual(rn.leaf_group("m.xmod.xi2.xota.xmp2.msky130_fd_pr__pfet_01v8.id"), "ota2")
        self.assertEqual(rn.leaf_group("m.xmod.xi1.xsti_p.msky130_fd_pr__nfet_01v8_lvt.id"), "int1_switches")
        self.assertEqual(rn.leaf_group("m.xmod.xi2.xsbi_n_p.msky130_fd_pr__pfet_01v8_lvt.id"), "int2_switches")
        self.assertEqual(rn.leaf_group("m.xmod.xcmp.xq_na.msky130_fd_pr__nfet_01v8.id"), "comparator")
        self.assertEqual(rn.leaf_group("r.xmod.xcmp.xr_lp.ra.rs1"), "comparator")
        self.assertEqual(rn.leaf_group("m.xmod.xclk.xnphi1_na.msky130_fd_pr__nfet_01v8.id"), "clkgen")
        self.assertEqual(rn.leaf_group("r.xtop.foo.rs1"), "other")

    def test_leaf_summary_sums_power_by_group_and_finds_the_shared_diodes(self):
        s = rn.leaf_summary(q_measurements()["fl_grade"])
        self.assertAlmostEqual(s["listed_V2"], 2.8e-9 * 0.28 + 2e-21 + 1e-36)
        self.assertEqual(set(s["by_group_V2"]), {"ota1", "ota2", "int1_switches"})
        self.assertEqual(set(s["shared_bias_leaves_V2"]), {_XMB1.format(1, "1overf"), _XMB1.format(2, "1overf")})
        self.assertIsNone(rn.leaf_summary(entry(1.0)))

    def test_the_closed_loop_tau_is_read_from_the_thermal_spectrum(self):
        self.assertAlmostEqual(rn.closed_loop_tau(1.4824e-8, 2.1382e-8), 7.71e-9, delta=0.02e-9)
        self.assertIsNone(rn.closed_loop_tau(0.0, 1.0))

    def test_corners_with_errors_missing_values_or_incomplete_decompositions_are_refused(self):
        self.assertEqual(rn.corners_ok({"a": {"status": "pass", "diagnostics": [], "m": q_measurements()}}), [])
        bad = {"a": {"status": "error", "diagnostics": ["nonconvergence"], "m": q_measurements()},
               "b": {"status": "pass", "diagnostics": [], "m": q_measurements(residual=1.0)},
               "c": {"status": "pass", "diagnostics": [], "m": dict(q_measurements(), nz_tot=entry(None))}}
        why = rn.corners_ok(bad)
        self.assertEqual([w[0] for w in why], ["a", "b", "c"])
        self.assertIn("nonconvergence", why[0][1])
        self.assertIn("incomplete", why[1][1])
        self.assertIn("no value", why[2][1])

    def test_grade_sums_both_stages_and_compares_with_the_two_lines(self):
        g = graded()["grade"]
        self.assertAlmostEqual(g["flicker_stage1_V2"], REF * (2.8e-9 + 3.0e-9 / 128), delta=REF * 3.1e-9 * 3e-3)
        self.assertLess(g["flicker_stage2_V2"], g["flicker_stage1_V2"] * 2e-3)
        self.assertLess(abs(graded()["stage1"]["flicker_shape_closure_rel"]), 5e-3)
        self.assertAlmostEqual(g["flicker_V2"], g["flicker_stage1_V2"] + g["flicker_stage2_V2"])
        self.assertAlmostEqual(g["flicker_margin_db"], 10 * math.log10(1.43e-10 / g["flicker_V2"]))
        self.assertEqual(g["flicker_verdict"], "fail")
        self.assertAlmostEqual(g["thermal_stage1_V2"], REF * (9.0e-12 + 1.4e-8 / 128), delta=REF * 1.1e-10 * 3e-3)
        self.assertAlmostEqual(g["thermal_V2"], g["thermal_stage1_V2"] + g["thermal_stage2_V2"])
        self.assertAlmostEqual(g["thermal_margin_db"], 10 * math.log10(4.5e-10 / g["thermal_V2"]))
        self.assertTrue(4.7e-10 < g["thermal_V2"] < 4.8e-10)    # the hand values sit just over the line
        # the estimate misses the line, but its lower bound (baseband alone) does not, and the
        # upper bound (fold at 2.016x) is above it: the fold's placement decides, so unresolved
        self.assertLess(g["thermal_lower_V2"], 4.5e-10)
        self.assertGreater(g["thermal_upper_V2"], 4.5e-10)
        self.assertEqual(g["thermal_verdict"], "unresolved")

    def test_the_grade_is_a_verdict_on_both_sides_of_the_line(self):
        g = graded(q_measurements(scale=0.05), q_measurements(scale=0.05))["grade"]
        self.assertEqual(g["thermal_verdict"], "pass")      # even the bound meets the line
        self.assertEqual(g["flicker_verdict"], "fail")      # 5 % of 1.1e-8 is still 16 x the line
        self.assertGreater(g["flicker_margin_db"], graded()["grade"]["flicker_margin_db"])

    def test_a_leaky_loop_changes_the_second_stage_and_barely_the_first(self):
        ideal, leaky = graded()["grade"], graded(pole=lm.leak_pole(550.0))["grade"]
        self.assertGreater(leaky["flicker_stage2_V2"], ideal["flicker_stage2_V2"] * 1.03)
        self.assertLess(abs(leaky["flicker_stage1_V2"] / ideal["flicker_stage1_V2"] - 1.0), 1e-2)

    def test_the_shared_bias_cross_term_is_bounded_not_added(self):
        b = graded()["shared_bias_cross_term_bound"]
        self.assertGreater(b["flicker_V2"], 0.0)
        self.assertGreater(b["thermal_V2"], 0.0)
        g = graded()
        # added to the upper bound only, never to the estimate
        self.assertAlmostEqual(g["grade"]["thermal_with_cross_term_bound_V2"],
                               g["grade"]["thermal_V2"] + b["thermal_V2"])

    def test_a_diode_the_list_omits_cannot_zero_the_cross_term_bound(self):
        """Neither list names an XMB1 source, but each omits power the diodes could hold."""
        none = graded(q_measurements(xmb1_fl=0.0, xmb1_th=0.0))["shared_bias_cross_term_bound"]
        self.assertGreater(none["flicker_V2"], 0.0)
        self.assertGreater(none["thermal_V2"], 0.0)

    def test_the_cross_term_is_bounded_by_the_band_power_it_could_come_from(self):
        g = graded()
        b = g["shared_bias_cross_term_bound"]
        # 2*sqrt(P1*P2) <= P1 + P2 <= every thermal/flicker power delivered by the two stages
        self.assertLessEqual(b["thermal_V2"], 2.0 * (g["stage1"]["thermal_in_V2"] * lm.fold_upper_factor()
                                                     + g["stage2"]["thermal_in_V2"] * lm.fold_upper_factor()))
        self.assertLessEqual(b["flicker_V2"], 2.0 * (g["stage1"]["flicker_in_V2"] * lm.fold_upper_factor()
                                                     + g["stage2"]["flicker_in_V2"] * lm.fold_upper_factor()))

    def test_the_loaded_pulse_width_and_the_aperture_bound(self):
        g = graded()
        w = g["aperture"]["phi2_loaded_widths"]
        self.assertAlmostEqual(w["phi2_half"]["width_s"], 96.4e-9, delta=1e-15)
        self.assertAlmostEqual(w["phi2_cond"]["width_s"], 96.3e-9, delta=1e-15)
        self.assertEqual(len(w["phi2_cond"]["pulses_s"]), 3)
        # tau = density^2 / (4 * power above fs/2), the mean of any single-pole mixture
        th_flat = 9.0e-12 / (mk.BW_HZ - mk.F0_HZ)
        tau = th_flat / (4 * 1.4e-8)
        self.assertAlmostEqual(g["aperture"]["tau_cl_mean_s"], tau, delta=1e-15)
        self.assertAlmostEqual(g["aperture"]["static_integral_over_count_bound"],
                               math.exp(-1.0) * tau / (2 * 96.3e-9), delta=1e-9)
        self.assertLess(g["aperture"]["static_integral_over_count_bound"], 2e-2)
        self.assertAlmostEqual(g["aperture"]["nominal_phase_s"], mk.TPER / 2)

    def test_the_archive_link_folds_everything_above_the_band(self):
        a = graded()["archive_link_stage1"]
        self.assertAlmostEqual(a["flicker_V2"], REF * (2.8e-9 * 1.02 + (4e-9 + 3e-9) / 128))
        self.assertAlmostEqual(a["thermal_V2"], REF * (9.0e-12 + (1e-9 + 1.4e-8) / 128))

    def test_the_summary_counts_what_the_corners_say(self):
        rows = {"a": graded(),
                "b": graded(q1=q_measurements(scale=0.8), clk=clk_measurements(p_ana=5e-4))}
        s = rn.summarize(rows)
        self.assertEqual(s["corner_count"], 2)
        self.assertEqual(s["flicker_fail_corners"], ["a", "b"])
        self.assertEqual(s["flicker_unresolved_corners"], [])
        self.assertEqual(s["flicker_V2_range"][0]["corner_id"], "b")
        self.assertEqual(s["flicker_V2_range"][1]["corner_id"], "a")
        self.assertEqual(s["flicker_margin_db_range"][0]["corner_id"], "a")
        self.assertLess(s["thermal_stage2_over_stage1_range"][0]["value"], 1.0)
        self.assertEqual(s["p_ana_W_range"][1]["corner_id"], "b")
        self.assertAlmostEqual(s["p_ana_W_range"][1]["value"], 5e-4)


class RequestShape(unittest.TestCase):
    def test_the_committed_decks_and_requests_match_the_builder(self):
        for v in mk.VARIANTS:
            self.assertEqual((HERE / f"modulator_noise_{v}.cir").read_text(), mk.deck_text(v), v)
            self.assertEqual(json.loads((HERE / f"request_{v}.json").read_text()), mk.variant_request(v), v)
            self.assertNotIn("@VARIANTNOTE@", (HERE / f"modulator_noise_{v}.cir").read_text())

    def test_the_noise_variants_are_the_full_grid_with_a_per_device_decomposition(self):
        for v in ("q1", "q2"):
            r = json.loads((HERE / f"request_{v}.json").read_text())
            self.assertEqual(r["corners"], {"process": list(PROCESS), "supply_v": {"vdda": [1.62, 1.8, 1.98]},
                                            "temperature_c": [-40, 27, 125]})
            self.assertEqual(r["analysis"]["kind"], "noise")
            self.assertEqual(r["analysis"]["args"].split()[-1], "1")     # pts_per_summary
            self.assertEqual(r["analysis"]["args"].split()[0], mk.VARIANTS[v]["output"])
            self.assertEqual(r["batch"]["capacity_wait_s"], sc.CAPACITY_WAIT_S)

    def test_required_keys_match_each_committed_request(self):
        for bias in (mk.IBIAS_A, mk.IBIAS_NEW_A):
            for v in mk.VARIANTS:
                path = HERE / f"request_{v}{mk.bias_suffix(bias)}.json"
                cards = json.loads(path.read_text())["measurements"]
                self.assertEqual(rn.keys_for(v), tuple(card["name"] for card in cards), path.name)

    def test_the_bands_are_the_ones_dr_009_grades(self):
        self.assertEqual(mk.F0_HZ, 80000.0 / 2 ** 16)
        by = {m["name"]: m["noise"] for m in json.loads((HERE / "request_q1.json").read_text())["measurements"]
              if "noise" in m}
        self.assertEqual(by["fl_grade"]["band_hz"], [mk.F0_HZ, mk.BW_HZ])
        self.assertEqual(by["fl_grade"]["mechanism"], "flicker")
        self.assertEqual(by["fl_fold"]["band_hz"], [mk.FS_HZ / 2, mk.F_HI])
        self.assertEqual(by["th_fold"]["mechanism"], "thermal")
        for name in ("nz_sub", "fl_sub", "th_sub"):
            self.assertEqual(by[name]["band_hz"], [mk.BW_HZ, mk.FS_HZ / 2])
        for name, body in by.items():
            self.assertEqual(("at_hz" in body) + ("band_hz" in body), 1, name)

    def test_the_assembled_bias_is_the_one_shared_current(self):
        for v in mk.VARIANTS:
            deck = (HERE / f"modulator_noise_{v}.cir").read_text()
            self.assertIn("Ibias vdda ibias 5u\n", deck, v)
            self.assertIn("Xmod vdda 0 vinp vinn vrefp vrefn vcm ibias clk bs modulator\n", deck, v)
        self.assertIn("Vclk clk 0 0\n", (HERE / "modulator_noise_q1.cir").read_text())
        clk = (HERE / "modulator_noise_clk.cir").read_text()
        self.assertIn("Eclk clk 0 VALUE={v(clk0)*v(vdda)}", clk)
        self.assertIn("Vclk0 clk0 0 PULSE(0 1 1e-08 2e-10 2e-10 9.745625e-08 1.953125e-07)", clk)

    def test_the_noise_decks_start_from_the_integrate_phase_and_keep_the_default_gmin(self):
        """A nodeset for every OTA, integrating and latch node, and no `.options`:
        without the nodeset the assembled DC solve finds a railed common-mode
        solution at some corners and none at others, and a gmin of 1e-9 shunts
        the capacitive feedback below ~100 Hz (a 1/f^2 artifact 64x the signal
        at the grading edge)."""
        self.assertEqual(set(mk.OTA_OP_V), {"cmx", "cr", "cs", "ct", "fa", "fb", "nz", "sa", "sb",
                                            "tail", "vbpd", "vcn", "vcp"})
        lines = mk.nodesets().splitlines()
        self.assertEqual(len(lines), 5)
        self.assertTrue(all(line.startswith(".nodeset ") for line in lines))
        for v in ("q1", "q2"):
            deck = (HERE / f"modulator_noise_{v}.cir").read_text()
            self.assertNotIn(".options", deck, v)
            self.assertNotIn("@NODESETS@", deck, v)
            self.assertEqual(deck.count(".nodeset "), 5, v)
            self.assertNotIn("gmin=", deck, v)
            for xi in ("xi1", "xi2"):
                self.assertIn(f"v(xmod.{xi}.xota.cr)=0.7758", deck)
                self.assertIn(f"v(xmod.{xi}.sump)=0.9", deck)
        # a corner on a wrong operating point is refused by the reference-validity limits
        req = json.loads((HERE / "request_q1.json").read_text())
        by = {m["name"]: m for m in req["measurements"]}
        self.assertEqual(by["nz_grade"]["limits"], {"max": mk.GRADE_RMS_MAX_V})
        self.assertEqual(by["fl_d10"]["limits"]["max"], mk.FL_20K_DENSITY_V_PER_RTHZ[1])
        self.assertEqual(by["th_d10"]["limits"]["min"], mk.TH_20K_DENSITY_V_PER_RTHZ[0])
        self.assertNotIn("limits", by["fl_d09"])
        self.assertLess(mk.GRADE_RMS_MAX_V, 3.4e-3)


class Record(unittest.TestCase):
    """The committed record-i143.json: the DR-009 component grades, 45 corners."""

    REC = HERE / "record-i143.json"

    @classmethod
    def setUpClass(cls):
        if not cls.REC.exists():
            raise unittest.SkipTest("record-i143.json not committed yet")
        cls.rec = json.loads(cls.REC.read_text())
        cls.corners = cls.rec["corners"]

    def test_the_record_ran_the_committed_requests_on_the_committed_netlists(self):
        for v in mk.VARIANTS:
            self.assertEqual(self.rec["request_sha256"][v], sc.sha256(HERE / f"request_{v}.json"), v)
            self.assertEqual(self.rec["deck_sha256"][v], sc.sha256(HERE / f"modulator_noise_{v}.cir"), v)
        for key, path in (("modulator_netlist_sha256", "design/modulator/modulator.spice"),
                          ("ota_netlist_sha256", "design/ota/ota_fd.spice"),
                          ("comparator_netlist_sha256", "design/modulator/comparator/comparator.spice")):
            self.assertEqual(self.rec[key], sc.sha256(HERE.parents[1] / path))
        self.assertEqual(self.rec["pdk_sources_stamp"],
                         "open_pdks " + self.rec["pdk_pin"]["open_pdks_revision"])
        self.assertEqual(self.rec["source"], "T")

    def test_every_corner_is_graded_consistently(self):
        self.assertEqual(set(self.corners), set(CORNER_IDS))
        for cid, r in self.corners.items():
            g = r["grade"]
            self.assertAlmostEqual(g["flicker_V2"], g["flicker_stage1_V2"] + g["flicker_stage2_V2"], msg=cid)
            self.assertAlmostEqual(g["thermal_V2"], g["thermal_stage1_V2"] + g["thermal_stage2_V2"], msg=cid)
            self.assertAlmostEqual(g["flicker_margin_db"], 10 * math.log10(1.43e-10 / g["flicker_V2"]), msg=cid)
            self.assertAlmostEqual(g["thermal_margin_db"], 10 * math.log10(4.5e-10 / g["thermal_V2"]), msg=cid)
            for tag, line in (("flicker", 1.43e-10), ("thermal", 4.5e-10)):
                lo, est, up = g[f"{tag}_lower_V2"], g[f"{tag}_V2"], g[f"{tag}_upper_V2"]
                self.assertLessEqual(lo, est, cid)
                self.assertLessEqual(est, up, cid)
                self.assertEqual(g[f"{tag}_verdict"], rn.verdict(lo, est, up, line), cid)
            self.assertLess(r["aperture"]["static_integral_over_count_bound"], 3e-2, cid)
            self.assertGreater(r["aperture"]["phi2_loaded_widths"]["phi2_cond"]["width_s"], 50e-9, cid)

    def test_the_record_carries_the_stimulus_per_variant_and_the_decimator_it_used(self):
        c = self.rec["conditions"]
        self.assertEqual(c["vin_pair_V"], {"q1": [1.2, 0.6], "q2": [1.2, 0.6], "clk": [0.93, 0.87]})
        self.assertEqual(c["vin_diff_V"], {"q1": 0.6, "q2": 0.6, "clk": 0.06})
        for v, (vp, vn) in c["vin_pair_V"].items():       # the decks say the same
            text = (HERE / f"modulator_noise_{v}.cir").read_text()
            self.assertRegex(text, rf"(?m)^Vinp vinp 0 {vp:g}\b")
            self.assertRegex(text, rf"(?m)^Vinn vinn 0 {vn:g}\b")
        L = self.rec["loop"]
        self.assertEqual(L["loop_model_sha256"], sc.sha256(HERE / "loop_model.py"))
        self.assertEqual(L["decimator_model_sha256"], sc.sha256(HERE.parents[1] / "verification/decimator/model.py"))
        self.assertEqual(L["decimator_coef_sha256"], sc.sha256(HERE.parents[1] / "rtl/decimator_coef.v"))

    def test_the_summary_is_what_the_corners_say(self):
        s = self.rec["summary"]
        self.assertEqual(s["corner_count"], sc.GRID_POINTS)
        for tag in ("flicker", "thermal"):
            for name, word in (("fail", "fail"), ("unresolved", "unresolved"), ("pass", "pass")):
                self.assertEqual(s[f"{tag}_{name}_corners"],
                                 sorted(c for c, r in self.corners.items() if r["grade"][f"{tag}_verdict"] == word))
            self.assertEqual(len(s[f"{tag}_fail_corners"]) + len(s[f"{tag}_unresolved_corners"])
                             + len(s[f"{tag}_pass_corners"]), sc.GRID_POINTS)
        worst = max(self.corners, key=lambda c: self.corners[c]["grade"]["flicker_V2"])
        self.assertEqual(s["flicker_V2_range"][1]["corner_id"], worst)

    def test_the_verdict_is_pinned(self):
        """What the run of 2026-12-10 measured on the committed converter, propagated through
        the reviewed loop model (one reference point, the decimator's response, the fold
        bracket): the 1/f line missed at every corner by at least 17 dB, whichever way the
        folded power falls; the thermal + shot verdict UNRESOLVED at all 45 corners (the
        point estimate misses the line at the 26 corners at 27 C and 125 C, but the bracket
        around the fold spans it everywhere). The README quotes these; the record is
        append-only, so they can only move by replacing the file, in the same PR as this pin
        and those sentences."""
        s = self.rec["summary"]
        self.assertFalse(self.rec["pass"])
        self.assertEqual((s["flicker_pass_count"], len(s["flicker_fail_corners"]),
                          len(s["flicker_unresolved_corners"])), (0, 45, 0))
        self.assertEqual((s["thermal_pass_count"], len(s["thermal_fail_corners"]),
                          len(s["thermal_unresolved_corners"])), (0, 0, 45))
        self.assertEqual(len(s["flicker_estimate_over_line_corners"]), 45)
        self.assertEqual(len(s["thermal_estimate_over_line_corners"]), 26)
        self.assertTrue(all(c.endswith(("27C", "125C")) for c in s["thermal_estimate_over_line_corners"]))
        self.assertEqual(s["flicker_V2_range"][0]["corner_id"], "sf/1.620V/-40C")
        self.assertEqual(s["flicker_V2_range"][1]["corner_id"], "fs/1.620V/125C")
        self.assertAlmostEqual(s["flicker_margin_db_range"][0]["value"], -20.74, places=2)
        self.assertAlmostEqual(s["flicker_margin_db_range"][1]["value"], -17.30, places=2)
        self.assertEqual(s["thermal_V2_range"][0]["corner_id"], "ss/1.620V/-40C")
        self.assertEqual(s["thermal_V2_range"][1]["corner_id"], "ss/1.980V/125C")
        self.assertAlmostEqual(s["thermal_margin_db_range"][0]["value"], -2.41, places=2)
        self.assertAlmostEqual(s["thermal_margin_db_range"][1]["value"], 2.25, places=2)
        self.assertAlmostEqual(s["thermal_upper_V2_range"][0]["value"], 5.13e-10, delta=1e-12)
        a = self.corners["tt/1.800V/27C"]["grade"]
        self.assertAlmostEqual(a["flicker_V2"], 1.1362e-8, delta=1e-12)
        self.assertAlmostEqual(a["thermal_V2"], 5.003e-10, delta=5e-14)
        self.assertAlmostEqual(a["thermal_lower_V2"], 3.60e-11, delta=1e-13)
        self.assertAlmostEqual(a["thermal_upper_V2"], 9.73e-10, delta=1e-12)
        folded = s["flicker_folded_in_V2_range"]
        self.assertAlmostEqual(folded[0]["value"] / 1.43e-10, 0.49, places=2)
        self.assertAlmostEqual(folded[1]["value"] / 1.43e-10, 0.92, places=2)
        self.assertLess(s["shared_bias_cross_term_bound_max_V2"], 5e-12)
        self.assertLess(s["aperture_over_count_bound_max"], 0.025)
        self.assertGreater(s["aperture_over_count_bound_max"], 0.02)

    def test_the_record_regrades_from_its_own_measurements(self):
        """regrade() on the record's own stage data gives the committed corner rows back."""
        k1 = rn.drawn_ratio()
        poles, _ = rn.gain_poles()
        rows = rn.regrade(self.rec, k1, k1, poles, 1.0 / k1)
        for cid, corner in self.corners.items():
            actual = rows[cid]["grade"]
            expected = corner["grade"]
            for key in ("flicker_V2", "thermal_V2", "thermal_upper_V2"):
                self.assertAlmostEqual(actual[key], expected[key], delta=1e-14 * expected[key], msg=(cid, key))
            self.assertEqual(actual["thermal_verdict"], expected["thermal_verdict"], cid)


class BiasVariant(unittest.TestCase):
    """DR-005 corrigendum 02 (issue #539): the 10 uA decks are generated files,
    and the 5 uA bench keeps its committed names and bytes."""

    def test_committed_decks_and_requests_match_the_generator(self):
        for bias in (mk.IBIAS_A, mk.IBIAS_NEW_A):
            x = mk.bias_suffix(bias)
            for v in mk.VARIANTS:
                self.assertEqual((HERE / f"modulator_noise_{v}{x}.cir").read_text(),
                                 mk.deck_text(v, bias))
                self.assertEqual(json.loads((HERE / f"request_{v}{x}.json").read_text()),
                                 json.loads(json.dumps(mk.variant_request(v, bias))))

    def test_only_the_bias_source_differs_electrically(self):
        for v in mk.VARIANTS:
            old, new = ([ln for ln in mk.deck_text(v, b).splitlines() if not ln.startswith("*")]
                        for b in (mk.IBIAS_A, mk.IBIAS_NEW_A))
            self.assertEqual([(a, b) for a, b in zip(old, new) if a != b],
                             [("Ibias vdda ibias 5u", "Ibias vdda ibias 10u")])


class NominalRecord(unittest.TestCase):
    REC = HERE / "record-i539-ib10u-tt.json"

    def test_regrade_keeps_the_source_corner_coverage(self):
        src = json.loads(self.REC.read_text())
        with tempfile.TemporaryDirectory() as td:
            out = rn.regrade_record(self.REC, pathlib.Path(td) / "r.json")
        self.assertEqual(out["conditions"]["corner_set"], src["conditions"]["corner_set"])
        self.assertEqual(out["summary"]["corner_count"], 1)

    def test_it_binds_the_executed_request_apart_from_the_parent_grid(self):
        rec = json.loads(self.REC.read_text())
        self.assertNotIn("request_sha256", rec)
        for v in mk.VARIANTS:
            path = HERE / f"request_{v}_ib10u.json"
            self.assertEqual(rec["grid_request_sha256"][v], sc.sha256(path))
            self.assertEqual(rec["executed_request_sha256"][v],
                             hashlib.sha256(sc.probe_request_text(path).encode()).hexdigest())


class VariantCache(unittest.TestCase):
    """A requested variant is never served from .partials/; an unrequested one
    only when its request and deck hashes still match."""

    PIN = json.loads((HERE.parent / "pdk.json").read_text())

    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.tmp = pathlib.Path(scratch.name)
        self.circuit = rn.circuit_identity(self.PIN)

    def key(self, v, suffix="_ib10u"):
        return rn.variant_key(v, suffix, self.circuit)

    def run_variants(self, run, submit):
        with mock.patch.object(rn, "PARTIALS", self.tmp), mock.patch.object(rn, "run_klt", submit):
            return rn.run_variants(run, "_ib10u", False, self.tmp, 3, pin=self.PIN, pdk_root=None)

    def cache(self, v, key, rep=None):
        (self.tmp / f"{v}_ib10u.json").write_text(json.dumps({"key": key, "report": rep}))

    def report(self, variant, probe=False, suffix="_ib10u"):
        measurements = clk_measurements() if variant == "clk" else q_measurements()
        points = rn.expected_corners(probe)
        self.assertEqual(len(points), 1 if probe else 45)
        return {
            "environment": {
                "netlist_sha256": self.key(variant, suffix)["deck_sha256"],
                "netlist_closure": [{"path": p, "sha256": self.circuit[k]}
                                    for k, p in rn.NETLISTS.items()],
            },
            "provenance": {"klt_version": "fixture",
                           "pdk": {"name": self.PIN["variant"], "version": self.PIN["sources_stamp"]}},
            "corners": [{"corner_id": cid, "process": p, "supply_v": {"vdda": v},
                         "temperature_c": t, "status": "pass",
                         "measurements": [{**m, "name": n} for n, m in measurements.items()]}
                        for cid, (p, v, t) in points.items()],
        }

    def run_nominal_record(self, reports, *, bias=10):
        out = self.tmp / "probe.json"
        argv = ["run_noise.py", "--probe", "--record", "--ibias-total-ua", str(bias),
                "--record-name", str(out)]
        with mock.patch.object(sys, "argv", argv), \
                contextlib.redirect_stdout(io.StringIO()), \
                mock.patch.object(rn, "require_pinned_stamp", return_value=(self.tmp, self.PIN["sources_stamp"])), \
                mock.patch.object(rn, "run_klt", side_effect=lambda *a, **k: (reports[a[3]], {})):
            code = rn.main()
        return code, out

    def test_requested_variant_failure_is_not_replaced_by_the_cache(self):
        self.cache("q1", self.key("q1"), self.report("q1"))
        self.assertIsNone(self.run_variants(("q1",), lambda *a, **k: None))

    def test_missing_or_stale_cache_refuses(self):
        for v in rn.VARIANTS:
            self.cache(v, self.key(v, ""))
        self.assertIsNone(self.run_variants((), lambda *a, **k: self.fail("submitted")))

    def test_a_changed_included_netlist_invalidates_the_cache(self):
        for k in rn.NETLISTS:
            for v in rn.VARIANTS:
                self.cache(v, {**self.key(v), k: "0" * 64})
            self.assertIsNone(self.run_variants((), lambda *a, **kw: self.fail("submitted")), k)

    def test_a_report_under_a_forged_cache_key_is_checked_again(self):
        for v in rn.VARIANTS:
            report = self.report(v, suffix="" if v == "clk" else "_ib10u")
            self.cache(v, self.key(v), report)
        self.assertIsNone(self.run_variants((), lambda *a, **kw: self.fail("submitted")))

    def test_reports_with_different_top_level_decks_cannot_be_mixed(self):
        reports = {v: self.report(v, probe=True, suffix="") for v in rn.VARIANTS}
        reports["clk"] = self.report("clk", probe=True)
        code, out = self.run_nominal_record(reports, bias=5)
        self.assertEqual(code, 1)
        self.assertFalse(out.exists())

    def test_noise_circuit_cannot_change_between_variants(self):
        before, after = self.circuit, {**self.circuit, "ota_netlist_sha256": "0" * 64}
        reports = {v: self.report(v, probe=True) for v in rn.VARIANTS}
        with mock.patch.object(rn, "circuit_identity", side_effect=(before, before, after)):
            code, out = self.run_nominal_record(reports)
        self.assertEqual(code, 1)
        self.assertFalse(out.exists())

    def test_nominal_record_refuses_one_variant_at_another_corner(self):
        reports = {v: self.report(v, probe=True) for v in rn.VARIANTS}
        clk = reports["clk"]["corners"][0]
        clk.update(corner_id="ss/1.620V/125C", process="ss",
                   supply_v={"vdda": 1.62}, temperature_c=125)
        code, out = self.run_nominal_record(reports)
        self.assertEqual(code, 1)
        self.assertFalse(out.exists())

    def test_nominal_record_refuses_a_missing_new_clock_measurement(self):
        reports = {v: self.report(v, probe=True) for v in rn.VARIANTS}
        cards = mk.transient_measurements() + [sc.measurement("vdda_mv", "1000*vdda_v", "mV")]
        err = io.StringIO()
        with mock.patch.object(mk, "transient_measurements", return_value=cards), contextlib.redirect_stderr(err):
            code, out = self.run_nominal_record(reports)
        self.assertEqual(code, 1)
        self.assertIn("clk tt/1.800V/27C: missing measurements: vdda_mv", err.getvalue())
        self.assertFalse(out.exists())

    def test_grid_requires_every_point_once_even_with_the_right_row_count(self):
        clk = self.report("clk")
        clk["corners"][-1] = clk["corners"][0]
        self.assertIsNone(self.run_variants(("clk",), lambda *a, **kw: (clk, {})))
        self.assertFalse((self.tmp / "clk_ib10u.json").exists())

    def test_missing_fleet_worker_refuses_cleanly_and_preserves_resume(self):
        clk = self.report("clk")
        clk["environment"]["remote"] = {"fleet": [{"job_id": "complete"}, None]}
        outdir = self.tmp / "klt-run" / "out-clk_ib10u"
        outdir.mkdir(parents=True)
        checkpoint = outdir / "batch-shards.json"
        checkpoint.write_text("{}")
        failed = mock.Mock(return_value=(clk, {}))
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertIsNone(self.run_variants(("clk",), failed))
        self.assertIn("lost shard", err.getvalue())
        self.assertFalse((self.tmp / "clk_ib10u.json").exists())
        self.assertTrue(checkpoint.is_file())

        for v in ("q1", "q2"):
            self.cache(v, self.key(v), self.report(v))
        completed = mock.Mock(return_value=(self.report("clk"), {}))
        self.assertIsNotNone(self.run_variants(("clk",), completed))
        self.assertTrue(completed.call_args.kwargs["resume"])
        self.assertTrue((self.tmp / "clk_ib10u.json").is_file())

    def test_nominal_record_keeps_verified_hashes_and_the_single_grade(self):
        reports = {v: self.report(v, probe=True) for v in rn.VARIANTS}
        code, out = self.run_nominal_record(reports)
        self.assertTrue(out.is_file())
        record = json.loads(out.read_text())
        self.assertEqual(code, 0 if record["pass"] else 1)
        self.assertEqual(record["summary"]["corner_count"], 1)
        self.assertEqual(list(record["corners"]), ["tt/1.800V/27C"])
        self.assertEqual(record["ota_netlist_sha256"], self.circuit["ota_netlist_sha256"])
        self.assertEqual(record["deck_sha256"]["clk"], self.key("clk")["deck_sha256"])
        self.assertEqual(record["executed_request_sha256"]["clk"], hashlib.sha256(
            sc.probe_request_text(HERE / "request_clk_ib10u.json").encode()).hexdigest())


if __name__ == "__main__":
    unittest.main()
