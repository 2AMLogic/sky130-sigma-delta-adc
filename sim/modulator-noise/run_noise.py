#!/usr/bin/env python3
"""Assembled-modulator noise runner: DR-009's component grades (issue #143).

Submits three `klt sim` requests over the DR-002 full grid to the batch fleet
(never a local grid): the static-phi2 `.noise` of the assembled modulator at
the assembled bias, read across each integrator's `Ci` (`q1`, `q2`), and a
short clocked transient for the loaded phi2 pulse and the analog power
(`clk`). It then propagates each stage's measured increments through the
clocked loop and the decimator (loop_model.py) and grades, per corner:

- both OTAs' flicker, referred to the converter input, over
  [1.2207 Hz, 20 kHz], against 1.43e-10 V^2;
- their thermal + shot noise including the phi2 switches once, against
  4.5e-10 V^2.

`--probe` runs one tt/27C/1.8V corner of each variant locally and prints the
grade without writing anything. `--record` is append-only.
"""
import argparse
import hashlib
import json
import math
import pathlib
import re
import sys
import tempfile
from itertools import product

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
import make_request as mk  # noqa: E402
from settling_common import (corner_key, join_continuations, klt_version,  # noqa: E402
                             probe_request_text, refuse_existing_output,
                             report_identity_problems, require_pinned_stamp,
                             run_klt, save_partial, sha256)
import loop_model as lm  # noqa: E402

INTEGRATOR_NETLIST = REPO / "design/integrator/integrator.spice"
# sky130A MIM at the typical cap section, the constants sim/integrator-noise/
# run_noise.py derives its drawn capacitors with (test_run_noise.py checks the
# two agree): area and perimeter terms and the m3 width/length offset.
CAMIMC_F_PER_UM2, CPMIMC_F_PER_UM, M3_DW_UM = 2.0e-15, 0.19e-15, -0.025


def drawn_ratio(netlist=INTEGRATOR_NETLIST):
    """Cs/Ci as drawn in the integrator cell (not the 1 pF / 2 pF planning values).

    k1 = k2 = Cs/Ci: both stages are the same cell. It is the referral each
    stage's Ci increment is divided by to put it at that stage's input, which
    is how the signal itself is referred.
    """
    geo = {}
    for line in join_continuations(pathlib.Path(netlist).read_text()):
        m = re.match(r"^X(Csi|Ci)_([pn])\s+.*\bW=([0-9.eE+-]+)\s+L=([0-9.eE+-]+)", line)
        if m:
            geo.setdefault(m.group(1), []).append((float(m.group(3)), float(m.group(4))))
    def farads(key):
        w, l = geo[key][0]
        wc, lc = w + M3_DW_UM, l + M3_DW_UM
        return CAMIMC_F_PER_UM2 * wc * lc + CPMIMC_F_PER_UM * 2.0 * (wc + lc)
    return farads("Csi") / farads("Ci")

ARTIFACTS = HERE / ".artifacts"   # raw klt reports / batch receipts, gitignored
PARTIALS = HERE / ".partials"     # per-variant results and klt's shard maps, gitignored
VARIANTS = ("q1", "q2", "clk")
# The netlists the decks `.include`: record key -> repo-relative path.
NETLISTS = {
    "modulator_netlist_sha256": "design/modulator/modulator.spice",
    "ota_netlist_sha256": "design/ota/ota_fd.spice",
    "comparator_netlist_sha256": "design/modulator/comparator/comparator.spice",
}
GAIN_RECORD = REPO / "sim/ota-gain/record.json"

FLICKER_LINE_V2 = 1.43e-10        # DR-009, both OTAs combined
AMP_THERMAL_LINE_V2 = 4.5e-10     # DR-009, both OTAs and their phi2 switches, once
FLICKER = "flicker"
COMPLETENESS_TOL = 1e-3           # klt's own: leaf power sum vs onoise_spectrum
SHAPE_TOL = 0.10                  # spot-derived spectrum vs the band integral

Q_KEYS = ("nz_tot", "nz_bb", "nz_audio", "nz_grade", "nz_sub", "nz_fold",
          "nz_rms_trunc1", "nz_rms_trunc2", "trunc_vs_total_rms_rel",
          "nz_dens_100meg", "nz_dens_top", "nz_total_native", "total_vs_native_rel",
          "fl_grade", "fl_bb", "fl_sub", "fl_fold", "th_bb", "th_sub", "th_fold",
          *(f"fl_d{i:02d}" for i in range(1, len(mk.SPOT_HZ) + 1)),
          *(f"th_d{i:02d}" for i in range(1, len(mk.SPOT_HZ) + 1)))
CROSS_KEYS = {"phi2_half": ("x_phi2_half_rise", "x_phi2_half_fall"),
              "phi2_cond": ("x_phi2_cond_rise", "x_phi2_cond_fall")}
CLK_KEYS = ("p_ana", "vdda_v", *(k for pair in CROSS_KEYS.values() for k in pair))
KEYS = {"q1": Q_KEYS, "q2": Q_KEYS, "clk": CLK_KEYS}

# Noise values are read as rms volts by klt; every band integral is carried
# as a variance from here on.
BANDS = ("fl_grade", "fl_bb", "fl_sub", "fl_fold", "th_bb", "th_sub", "th_fold", "nz_tot",
         "nz_bb", "nz_grade", "nz_sub", "nz_fold", "nz_rms_trunc1", "nz_rms_trunc2")

_LEAF = re.compile(r"\.xmod\.(xi1\.xota|xi2\.xota|xi1|xi2|xcmp|xclk)\.")
_SHARED = ".xota.xmb1."


def _db(line, value):
    return None if not value else 10.0 * math.log10(line / value)


def extract(rep):
    """{corner_id: {measurement name: entry}} with the `noise`/`crossings`
    siblings kept: run_klt's per-corner dict keeps values only."""
    out = {}
    for c in rep["corners"]:
        out[c["corner_id"]] = {"status": c["status"],
                               "diagnostics": [d.get("code") for d in c.get("diagnostics", [])],
                               "m": {x["name"]: x for x in c["measurements"]}}
    return out


def pulses(rise, fall):
    """Widths of the pulses whose rising edges are in `rise`, falls in `fall`."""
    out = []
    for t_rise in rise:
        later = [t for t in fall if t > t_rise]
        if later:
            out.append(min(later) - t_rise)
    return out


def leaf_group(name):
    """Which part of the assembled modulator a contributor leaf sits in."""
    m = _LEAF.search(name)
    if not m:
        return "other"
    key = m.group(1)
    return {"xi1.xota": "ota1", "xi2.xota": "ota2", "xi1": "int1_switches",
            "xi2": "int2_switches", "xcmp": "comparator", "xclk": "clkgen"}[key]


def leaf_summary(entry, depth=12):
    """Group powers (V^2) of one contributor list plus its `depth` loudest leaves."""
    cons = (entry or {}).get("noise", {}).get("contributors")
    if cons is None:
        return None
    groups, shared, smallest = {}, {}, None
    for c in cons:
        v = c["value"] ** 2
        g = leaf_group(c["name"])
        groups[g] = groups.get(g, 0.0) + v
        if _SHARED in c["name"]:
            shared[c["name"]] = v
        smallest = v
    return {"listed_V2": sum(groups.values()), "by_group_V2": dict(sorted(groups.items(), key=lambda kv: -kv[1])),
            "shared_bias_leaves_V2": shared, "smallest_listed_leaf_V2": smallest,
            "leaf_count": len(cons),
            "loudest": [{"name": c["name"], "var_V2": c["value"] ** 2, "mechanism": c["mechanism"]}
                        for c in cons[:depth]]}


def stage_grade(m, stage, k1, k2, pole, referral_v, leaves=None):
    """One stage's increments referred to the converter input and propagated."""
    g = referral_v ** 2
    band = {b: m[b]["value"] ** 2 for b in BANDS}
    # Spot densities as measured at the Ci probe, referred like the band
    # integral (times the referral), so the two are the same spectrum.
    spots_fl = [(hz, m[f"fl_d{i:02d}"]["value"] * referral_v) for i, hz in enumerate(mk.SPOT_HZ, 1)]
    fl_base, fl_closure = lm.shaped(spots_fl, band["fl_grade"] * g, stage, k1, k2, pole)
    fl_fold = lm.white_shaped(band["fl_fold"] * g, stage, k1, k2, pole)
    fold_factor = lm.fold_upper_factor()
    # Baseband thermal is white: its density is the band integral over the band.
    th_base = _white_baseband(band["th_bb"] * g, stage, k1, k2, pole)
    th_fold = lm.white_shaped(band["th_fold"] * g, stage, k1, k2, pole)
    return {
        "measured_V2": band,
        "referral_v": referral_v,
        "spectrum_flicker_V_per_rtHz": {f"{hz:g}": s for hz, s in spots_fl},
        "flicker_baseband_in_V2": fl_base,
        "flicker_folded_in_V2": fl_fold,
        "flicker_in_V2": (fl_base + fl_fold) if fl_base is not None else None,
        # Fold bounds (loop_model.fold_upper_factor): 0 <= folded <= factor * white estimate.
        "flicker_folded_upper_V2": fl_fold * fold_factor,
        "thermal_folded_upper_V2": th_fold * fold_factor,
        "thermal_baseband_in_V2": th_base,
        "thermal_folded_in_V2": th_fold,
        "thermal_in_V2": (th_base + th_fold) if th_base is not None else None,
        "flicker_shape_closure_rel": fl_closure,
        "thermal_shape_flat_rel": _flatness(m, "th_d"),
        # The dominant closed-loop time constant, from the stage's own thermal
        # spectrum: its flat density squared over four times the power above
        # fs/2 is 1/(4*ENBW), the tau of a single-pole response.
        "tau_cl_s": closed_loop_tau(band["th_fold"], m["th_d10"]["value"]),
        "leaves": leaves if leaves is not None else {
            "fl_grade": leaf_summary(m["fl_grade"]), "fl_fold": leaf_summary(m["fl_fold"]),
            "th_fold": leaf_summary(m["th_fold"])},
    }


def _white_baseband(band_var, stage, k1, k2, pole):
    """In-band power of a white baseband spectrum whose [F0, BW] integral is band_var."""
    return lm.shaped([(mk.F0_HZ, 1.0), (mk.BW_HZ, 1.0)], band_var, stage, k1, k2, pole)[0]


def closed_loop_tau(th_fold_v2, th_flat_v_per_rtHz):
    if not th_fold_v2 or not th_flat_v_per_rtHz:
        return None
    return th_flat_v_per_rtHz ** 2 / (4.0 * th_fold_v2)


def _flatness(m, prefix):
    """Density at 20 kHz over density at the grading edge (1 = white)."""
    a, b = m[f"{prefix}01"]["value"], m[f"{prefix}10"]["value"]
    return None if not a else b / a


def shared_bias_bound(s1, s2):
    """The most the two paths from each shared-bias source can add coherently.

    The only node both OTAs share is `ibias`, so the only sources reaching the
    output through both stages are the two `XMB1` diodes. For a source reaching
    the output with P1 through stage 1 and P2 through stage 2 the coherent sum
    is at most (sqrt(P1) + sqrt(P2))^2 instead of P1 + P2, an excess of
    2*sqrt(P1*P2) (path signs are not measured; the worst case is taken).

    Each Pi is bounded from ABOVE, so a diode the contributor list omitted
    cannot make the bound zero: Pi = (XMB1 power listed for stage i) + (the
    band's power the list omits, i.e. measured band total - listed total),
    delivered through the stage's propagation. Where no leaf list was kept
    (baseband thermal) the whole delivered band power stands in for Pi. Folded
    terms carry the fold upper factor.
    """
    out = {"flicker": 0.0, "thermal": 0.0}
    plan = (("flicker", "fl_grade", "flicker_baseband_in_V2", 1.0),
            ("flicker", "fl_fold", "flicker_folded_in_V2", lm.fold_upper_factor()),
            ("thermal", "th_fold", "thermal_folded_in_V2", lm.fold_upper_factor()),
            ("thermal", "th_bb", "thermal_baseband_in_V2", 1.0))
    for tag, band, key, factor in plan:
        p = []
        for st in (s1, s2):
            measured = st["measured_V2"][band]
            delivered = st[key] / (measured * st["referral_v"] ** 2)
            leaves = st["leaves"].get(band)
            if leaves is None:
                up = measured
            else:
                listed_xmb1 = sum((leaves.get("shared_bias_leaves_V2") or {}).values())
                up = min(measured, listed_xmb1 + max(measured - leaves["listed_V2"], 0.0))
            p.append(up * st["referral_v"] ** 2 * delivered * factor)
        out[tag] += 2.0 * math.sqrt(p[0] * p[1])
    return {"flicker_V2": out["flicker"], "thermal_V2": out["thermal"]}


def verdict(lower, estimate, upper, line):
    """pass: even the upper bound meets the line; fail: even the lower bound misses it."""
    if upper <= line:
        return "pass"
    if lower > line:
        return "fail"
    return "unresolved"


def stage_inputs_from_record(old, referral_v):
    """Rebuild a stage's `m` (and leaves) from a committed record's stage entry.

    The record keeps every measured band integral, the ten referred spot densities,
    the contributor summaries and the thermal time constant, which is all the
    propagation reads: a record can be re-propagated through a corrected loop
    model without re-running the simulator. Only the th_d01/th_d10 densities are
    reconstructed (from tau and the flatness ratio), and only their ratio and the
    derived tau are used.
    """
    m = {b: {"value": math.sqrt(v)} for b, v in old["measured_V2"].items()}
    for i, hz in enumerate(mk.SPOT_HZ, 1):
        m[f"fl_d{i:02d}"] = {"value": old["spectrum_flicker_V_per_rtHz"][f"{hz:g}"] / referral_v}
    flat = math.sqrt(old["tau_cl_s"] * 4.0 * old["measured_V2"]["th_fold"])
    m["th_d10"] = {"value": flat}
    m["th_d01"] = {"value": flat / old["thermal_shape_flat_rel"]}
    return m, old["leaves"]


def regrade(rec, k1, k2, poles, referral_v):
    """Every corner of a committed record, propagated again through the current loop model."""
    rows = {}
    for cid, old in rec["corners"].items():
        sts = []
        for n, name in ((1, "stage1"), (2, "stage2")):
            m, leaves = stage_inputs_from_record(old[name], referral_v)
            sts.append(stage_grade(m, n, k1, k2, poles.get(cid, 1.0), referral_v, leaves=leaves))
        rows[cid] = assemble(sts[0], sts[1], old["aperture"]["phi2_loaded_widths"], referral_v,
                             old["p_ana_W"])
    return rows


def grade(q1, q2, clk, k1, k2, pole, referral_v):
    s1 = stage_grade(q1, 1, k1, k2, pole, referral_v)
    s2 = stage_grade(q2, 2, k1, k2, pole, referral_v)
    widths = {}
    for tag, (rise, fall) in CROSS_KEYS.items():
        r = clk[rise].get("crossings", {}).get("times", [])
        f = clk[fall].get("crossings", {}).get("times", [])
        w = pulses(r, f)
        widths[tag] = {"pulses_s": w, "width_s": (sum(w) / len(w)) if w else None,
                       "cycle_s": mk.TPER}
    return assemble(s1, s2, widths, referral_v, clk["p_ana"]["value"])


def assemble(s1, s2, widths, referral_v, p_ana_w):
    aperture = widths["phi2_cond"]["width_s"]
    taus = [x for x in (s1["tau_cl_s"], s2["tau_cl_s"]) if x is not None]
    tau_mean = max(taus) if taus else None
    shared = shared_bias_bound(s1, s2)
    fl = s1["flicker_in_V2"] + s2["flicker_in_V2"]
    th = s1["thermal_in_V2"] + s2["thermal_in_V2"]
    g = referral_v ** 2
    m1 = s1["measured_V2"]
    over = lm.aperture_over_count_mixture_bound(aperture, tau_mean)
    # Bracket: lower = baseband alone (folded power zero, the static integral
    # over-counting by `over`); upper = fold at its bound, plus the shared-bias
    # cross-term bound.
    fl_lo = s1["flicker_baseband_in_V2"] + s2["flicker_baseband_in_V2"]
    th_lo = (s1["thermal_baseband_in_V2"] + s2["thermal_baseband_in_V2"]) * (1.0 - (over or 0.0))
    fl_up = fl_lo + sum(st["flicker_folded_in_V2"] for st in (s1, s2)) * lm.fold_upper_factor() + shared["flicker_V2"]
    th_up = (s1["thermal_baseband_in_V2"] + s2["thermal_baseband_in_V2"]
             + sum(st["thermal_folded_in_V2"] for st in (s1, s2)) * lm.fold_upper_factor()
             + shared["thermal_V2"])
    return {
        "stage1": s1, "stage2": s2,
        "aperture": {"phi2_loaded_widths": widths,
                     "nominal_phase_s": mk.TPER / 2.0,
                     "tau_cl_mean_s": tau_mean,
                     "static_integral_over_count_bound": over,
                     "bound_class": "any mixture of single-pole responses with the measured flat "
                                    "density and power (loop_model.aperture_over_count_mixture_bound); "
                                    "a model bound, not a measurement of the OTA's loaded response"},
        "shared_bias_cross_term_bound": shared,
        "grade": {
            "flicker_V2": fl, "flicker_line_V2": FLICKER_LINE_V2,
            "flicker_margin_db": _db(FLICKER_LINE_V2, fl),
            "flicker_lower_V2": fl_lo, "flicker_upper_V2": fl_up,
            "flicker_verdict": verdict(fl_lo, fl, fl_up, FLICKER_LINE_V2),
            "flicker_stage1_V2": s1["flicker_in_V2"], "flicker_stage2_V2": s2["flicker_in_V2"],
            "flicker_with_cross_term_bound_V2": fl + shared["flicker_V2"],
            "thermal_V2": th, "thermal_line_V2": AMP_THERMAL_LINE_V2,
            "thermal_margin_db": _db(AMP_THERMAL_LINE_V2, th),
            "thermal_lower_V2": th_lo, "thermal_upper_V2": th_up,
            "thermal_verdict": verdict(th_lo, th, th_up, AMP_THERMAL_LINE_V2),
            "thermal_stage1_V2": s1["thermal_in_V2"], "thermal_stage2_V2": s2["thermal_in_V2"],
            "thermal_with_cross_term_bound_V2": th + shared["thermal_V2"],
            "thermal_static_integral_over_count_bound_V2": None if over is None else th * over,
        },
        # The link record-i456.json uses, for comparison only: baseband plus
        # everything above BW / OSR, first stage alone, no loop weight.
        "archive_link_stage1": {
            "flicker_V2": g * (m1["fl_bb"] + (m1["fl_sub"] + m1["fl_fold"]) / mk.OSR),
            "thermal_V2": g * (m1["th_bb"] + (m1["th_sub"] + m1["th_fold"]) / mk.OSR),
        },
        "p_ana_W": p_ana_w,
    }


def gain_poles():
    """Integrator leak pole per corner from the committed OTA DC-gain record."""
    rec = json.load(open(GAIN_RECORD))
    return {cid: lm.leak_pole(c["dc_gain_v_per_v"]) for cid, c in rec["corners"].items()}, sha256(GAIN_RECORD)


def corners_ok(full):
    """Refusals for a corner whose klt decomposition or measurement is unusable."""
    bad = []
    for cid, c in full.items():
        if c["status"] != "pass":
            bad.append((cid, f"status {c['status']} ({', '.join(c['diagnostics']) or 'no diagnostics'})"))
        for name, x in c["m"].items():
            n = x.get("noise")
            if x.get("value") is None:
                bad.append((cid, f"{name} has no value"))
            elif n is not None and n.get("residual_relative") is not None and (
                    n["residual_relative"] > COMPLETENESS_TOL or n.get("unclassified_suffixes")):
                bad.append((cid, f"{name}: incomplete per-device decomposition"))
    return bad


def _dig(d, path):
    for k in path:
        if not isinstance(d, dict):
            return None
        d = d.get(k)
    return d


def _span(have):
    """[min, max] of [(value, corner_id)], each with its corner id."""
    if not have:
        return [{"corner_id": None, "value": None}, {"corner_id": None, "value": None}]
    lo, hi = min(have), max(have)
    return [{"corner_id": lo[1], "value": lo[0]}, {"corner_id": hi[1], "value": hi[0]}]


def summarize(rows):
    def grade_span(key):
        return _span([(r["grade"][key], cid) for cid, r in rows.items() if r["grade"].get(key) is not None])

    def stage_sum(key):
        def total(r):
            v = [r[s].get(key) for s in ("stage1", "stage2")]
            return sum(v) if None not in v else None
        return _span([(total(r), cid) for cid, r in rows.items() if total(r) is not None])

    def ratio_span(mech):
        def ratio(r):
            a, b = r["grade"].get(f"{mech}_stage1_V2"), r["grade"].get(f"{mech}_stage2_V2")
            return b / a if a and b else None
        return _span([(ratio(r), cid) for cid, r in rows.items() if ratio(r) is not None])

    def with_verdict(key, v):
        return sorted(cid for cid, r in rows.items() if r["grade"].get(key) == v)

    def max_of(fn):
        vals = [fn(r) for r in rows.values()]
        vals = [v for v in vals if v is not None]
        return max(vals) if vals else None

    f_fail, t_fail = with_verdict("flicker_verdict", "fail"), with_verdict("thermal_verdict", "fail")
    f_unres, t_unres = with_verdict("flicker_verdict", "unresolved"), with_verdict("thermal_verdict", "unresolved")
    f_pass, t_pass = with_verdict("flicker_verdict", "pass"), with_verdict("thermal_verdict", "pass")
    return {
        "corner_count": len(rows),
        "flicker_line_V2": FLICKER_LINE_V2, "thermal_line_V2": AMP_THERMAL_LINE_V2,
        "flicker_V2_range": grade_span("flicker_V2"), "flicker_margin_db_range": grade_span("flicker_margin_db"),
        "flicker_fail_corners": f_fail, "flicker_unresolved_corners": f_unres,
        "flicker_pass_corners": f_pass, "flicker_pass_count": len(f_pass),
        "flicker_estimate_over_line_corners": sorted(
            cid for cid, r in rows.items() if r["grade"]["flicker_V2"] > FLICKER_LINE_V2),
        "flicker_upper_V2_range": grade_span("flicker_upper_V2"),
        "flicker_lower_V2_range": grade_span("flicker_lower_V2"),
        "thermal_V2_range": grade_span("thermal_V2"), "thermal_margin_db_range": grade_span("thermal_margin_db"),
        "thermal_fail_corners": t_fail, "thermal_unresolved_corners": t_unres,
        "thermal_pass_corners": t_pass, "thermal_pass_count": len(t_pass),
        "thermal_estimate_over_line_corners": sorted(
            cid for cid, r in rows.items() if r["grade"]["thermal_V2"] > AMP_THERMAL_LINE_V2),
        "thermal_upper_V2_range": grade_span("thermal_upper_V2"),
        "thermal_lower_V2_range": grade_span("thermal_lower_V2"),
        "flicker_stage1_V2_range": grade_span("flicker_stage1_V2"),
        "flicker_stage2_over_stage1_range": ratio_span("flicker"),
        "thermal_stage2_over_stage1_range": ratio_span("thermal"),
        "flicker_folded_in_V2_range": stage_sum("flicker_folded_in_V2"),
        "thermal_folded_in_V2_range": stage_sum("thermal_folded_in_V2"),
        "shared_bias_cross_term_bound_max_V2": max_of(
            lambda r: r["shared_bias_cross_term_bound"]["flicker_V2"]
            + r["shared_bias_cross_term_bound"]["thermal_V2"]),
        "phi2_cond_width_s_range": _span([
            (r["aperture"]["phi2_loaded_widths"]["phi2_cond"]["width_s"], cid) for cid, r in rows.items()
            if r["aperture"]["phi2_loaded_widths"]["phi2_cond"]["width_s"] is not None]),
        "aperture_over_count_bound_max": max_of(lambda r: r["aperture"]["static_integral_over_count_bound"]),
        "p_ana_W_range": _span([(r["p_ana_W"], cid) for cid, r in rows.items()]),
    }


CONDITIONS = {"vcm_V": 0.9, "vrefp_V": 1.5, "vrefn_V": 0.3, "ibias_uA": 5,
              # Per variant, as the decks drive them: the static-phi2 `.noise` decks (q1, q2)
              # hold vinp/vinn at 1.2/0.6 V; the clocked deck (clk) at 0.93/0.87 V.
              "vin_diff_V": {"q1": 0.6, "q2": 0.6, "clk": 0.06},
              "vin_pair_V": {"q1": [1.2, 0.6], "q2": [1.2, 0.6], "clk": [0.93, 0.87]},
              "corner_set": "DR-002 full grid, 5 process x 3 T x 3 Vdda"}
DECIMATOR_MODEL = REPO / "verification/decimator/model.py"
DECIMATOR_COEF = REPO / "rtl/decimator_coef.v"


def loop_record(k1, k2, gain_sha):
    return {"k1": k1, "k2": k2, "pole_source": "sim/ota-gain/record.json dc_gain_v_per_v",
            "gain_record_sha256": gain_sha, "loop_model_sha256": sha256(HERE / "loop_model.py"),
            "decimator_model_sha256": sha256(DECIMATOR_MODEL),
            "decimator_coef_sha256": sha256(DECIMATOR_COEF)}


def apply_model_text(rec):
    """The method sentences that describe the propagation and what it leaves out."""
    rec["method"]["propagation"] = (
        "each stage's raw Ci increment is referred to the converter input once, by 1/k1 "
        "(referral_v), the reference point the STF is measured to: input-equivalent gains are "
        "1/k1 for stage 1 and (z-p)/(k1*k2) for stage 2 (the raw output transfers k2/D and "
        "(z-p)/D over the STF k1*k2/D), so loop_model.weight() adds 1 for stage 1 and "
        "|(z-p)/k2|^2 for stage 2 on top of that referral. The decimator's own response "
        "(verification/decimator/model.py:chain_mag, the RTL's quantized coefficients, "
        "-0.0199..+0.0202 dB over 0..BW) weights the spectrum frequency by frequency. Slow "
        "1/f noise keeps its measured spectrum below fs/2 (ten spot densities across the band, "
        "log-log interpolated, scaled to the measured band integral; the unscaled residual is "
        f"reported as flicker_shape_closure_rel and gated at {SHAPE_TOL:g}).")
    rec["method"]["fold"] = (
        "only source power above fs/2 folds, and the static read gives its TOTAL, not where it "
        "sits. The grade's point estimate spreads it uniformly over the images (exact for a "
        "flat density). The folded term is bracketed: 0 <= folded <= fs/(fs/2 - BW) = 2.016 x "
        "the estimate, the upper factor holding only if the density does not rise above fs/2 "
        "(an ASSUMPTION; verifying it, or replacing it, needs the density read in the image "
        "bands k*fs +/- BW, which this bench does not report). A corner is `pass` only if its "
        "upper bound meets the line, `fail` only if its lower bound (baseband alone) misses it, "
        "else `unresolved`.")
    rec["method"]["shared_bias"] = (
        "the only node both OTAs share is ibias, so the only sources with a path through both "
        "stages are the two XMB1 diodes. The coherent sum is bounded by the worst case (equal "
        "signs at the output): an excess of at most 2*sqrt(P1*P2), with each Pi the XMB1 power "
        "the stage's contributor list shows PLUS all the band power the list omits (so a diode "
        "outside the list cannot zero the bound), and the whole band power where no list was "
        "kept (baseband thermal). Folded terms carry the fold factor. It is added to the "
        "upper bound of each grade, not to the estimate.")
    rec["method"]["aperture"] = (
        "the loaded phi2 pulse width is measured per corner at half supply and at 1.3 V (about "
        "vcm + Vth of the lvt NMOS phi2 switches). The static `.noise` integral is the "
        "steady-state small-signal variance; the flat density and the power above fs/2 fix only a "
        "MEAN time constant (S0/(4P)). The un-built share at the 1.3 V width is bounded over any "
        "mixture of single-pole responses with that mean: e^-1 * tau_mean / (2T) "
        "(loop_model.aperture_over_count_mixture_bound). It is a model bound inside that class "
        "(no zeros, no higher-order tails), not a measurement of the OTA's loaded response, and "
        "it only lowers the thermal lower bound.")
    rec["leaves_out"] = [
        "the clocked path is the linear sampled-data loop with drawn coefficients, not extracted "
        "from the transistor-level converter: no transistor-level transient-noise or "
        "perturbation run confirms the STF or the second-stage shaping at the assembled bias",
        "where the noise above fs/2 sits: the images' densities are not read, so the folded term "
        "is bracketed (method.fold) and the amplifier thermal verdict is unresolved wherever the "
        "line falls inside that bracket. The measurement that settles it: the thermal and "
        "flicker density integrated over each image band [k*fs - BW, k*fs + BW]",
        "the loaded response beyond a single-pole mixture: the aperture bound is a model bound; "
        "settling it needs a transistor-level step or transient-noise run of the loaded phase",
        "the shared-bias cross term is an upper bound on its magnitude: path signs are not "
        "measured",
        "large-signal operation: the static phi2 read is small-signal about one operating "
        "point, so slew-limited phases and signal-dependent transconductance are not in it",
        "mismatch: nominal grid, no Monte Carlo, so a tail or bias device's noise stays "
        "common-mode inside an OTA; mismatch would let part of it reach the differential output",
        "reference and bias noise at the boundary (DR-005: ideal and noiseless), clock jitter, "
        "comparator and clkgen noise graded here only as they appear at the two Ci probes",
        "layout parasitics (DR-001 item 4, post-layout)",
    ]
    return rec


def regrade_record(src_path, out_path):
    """Re-propagate a committed record's own measurements through the current loop model."""
    src = json.load(open(src_path))
    k1 = k2 = drawn_ratio()
    poles, gain_sha = gain_poles()
    rows = regrade(src, k1, k2, poles, 1.0 / k1)
    summary = summarize(rows)
    rec = dict(src)
    rec["loop"] = loop_record(k1, k2, gain_sha)
    # What was simulated is the source's: its bias and its corner coverage.
    rec["conditions"] = {**CONDITIONS, **{k: src["conditions"][k] for k in ("ibias_uA", "corner_set")}}
    rec["summary"], rec["corners"] = summary, rows
    rec["pass"] = all(not summary[k] for k in ("flicker_fail_corners", "flicker_unresolved_corners",
                                               "thermal_fail_corners", "thermal_unresolved_corners"))
    rec["method"] = dict(src["method"])
    rec["regraded_from"] = {
        "note": ("the measured band integrals, spot densities, contributor lists and loaded pulse "
                 "widths are the first run's, unchanged; only the propagation (loop_model.py, the "
                 "decimator weight, the bounds) was corrected after review. No simulation was re-run."),
        "previous_record_sha256": sha256(src_path)}
    apply_model_text(rec)
    out_path.write_text(json.dumps(rec, indent=2) + "\n")
    return rec


def circuit_identity(pin):
    return {**{k: sha256(REPO / p) for k, p in NETLISTS.items()},
            "pdk_sources_stamp": pin["sources_stamp"]}


def variant_key(v, x, circuit):
    return {**circuit, "request_sha256": sha256(HERE / f"request_{v}{x}.json"),
            "deck_sha256": sha256(HERE / f"modulator_noise_{v}{x}.cir")}


def expected_corners(probe):
    """The requested DR-002 grid (or its nominal probe), keyed by klt corner ID."""
    grid = mk.variant_request("clk")["corners"]
    points = [("tt", 1.8, 27)] if probe else product(
        grid["process"], grid["supply_v"]["vdda"], grid["temperature_c"])
    return {f"{p}/{v:.3f}V/{t:g}C": (p, v, t) for p, v, t in points}


def has_expected_corners(rep, expected, variant):
    # Verify the reported coordinates as well as the label we join on.
    try:
        reported = {c["corner_id"]: corner_key(c) for c in rep["corners"]}
    except (KeyError, TypeError):
        print(f"REFUSE: variant {variant} returned an incomplete corner identity", file=sys.stderr)
        return False
    if reported != expected or len(rep["corners"]) != len(expected):
        missing = sorted(expected.items() - reported.items())
        unexpected = sorted(reported.items() - expected.items())
        print(f"REFUSE: variant {variant} did not return each of the {len(expected)} requested "
              f"corners once (got {len(rep['corners'])}, missing {missing[:3]}, "
              f"unexpected {unexpected[:3]})", file=sys.stderr)
        return False
    return True


def run_variants(run, x, probe, tmp, hosts, *, pin, pdk_root):
    """Return verified variant results and their common circuit identity.

    A variant named in `run` is always simulated now: its saved result is never
    used in its place, so a failed submit cannot be reported as a result. klt's
    shard map is kept under .partials/ and a re-run passes --resume, which
    launches only the units a refused or lost shard left unrun.
    """
    results = {}
    circuit = circuit_identity(pin)
    expected = expected_corners(probe)
    keys = {v: variant_key(v, x, circuit) for v in VARIANTS}
    # requested variants first, so one can be simulated before the others exist
    for v in sorted(VARIANTS, key=lambda v: v not in run):
        partial = PARTIALS / f"{v}{x}.json"
        request_path = HERE / f"request_{v}{x}.json"
        key = keys[v]
        analysis = json.loads(request_path.read_text())["analysis"]
        probe_text = None
        if v not in run:
            try:
                saved = json.loads(partial.read_text())
            except (OSError, ValueError):
                saved = {}
            if probe or not isinstance(saved, dict) or saved.get("key") != key:
                print(f"REFUSE: no saved result of variant {v} for this request, deck, "
                      f"included netlists and PDK; run it with --variant {v}", file=sys.stderr)
                return None
            rep = saved.get("report") or {}
        else:
            probe_text = probe_request_text(request_path) if probe else None
            outdir = None if probe else PARTIALS / "klt-run" / f"out-{v}{x}"
            res = run_klt(request_path, probe, tmp, v, None,
                          artifacts_dir=None if probe else pathlib.Path(f"{ARTIFACTS}{x}"),
                          keys=KEYS[v], hosts=None if probe else hosts, outdir=outdir,
                          resume=outdir is not None and (outdir / "batch-shards.json").exists(),
                          probe_text=probe_text, pdk_root=pdk_root if probe else None)
            if res is None:
                print(f"REFUSE: variant {v} returned no usable report", file=sys.stderr)
                return None
            rep, _ = res
        if variant_key(v, x, circuit_identity(pin)) != key:
            print(f"REFUSE: the circuit, deck or request changed during variant {v}", file=sys.stderr)
            return None
        bad = report_identity_problems(rep, {p: circuit[k] for k, p in NETLISTS.items()},
                                       pin, deck_sha256=key["deck_sha256"])
        if bad:
            print(f"REFUSE: variant {v} report identity: {'; '.join(bad)}", file=sys.stderr)
            return None
        if not has_expected_corners(rep, expected, v):
            continue
        corners = extract(rep)
        problems = corners_ok(corners)
        required = set(KEYS[v])
        for cid, c in corners.items():
            if missing := required - c["m"].keys():
                problems.append((cid, f"missing measurements: {', '.join(sorted(missing))}"))
        if problems:
            for cid, why in problems:
                print(f"REFUSE: {v} {cid}: {why}", file=sys.stderr)
            continue
        if not probe and v in run:
            save_partial(partial, {"key": key, "report": rep})
        results[v] = {"report": rep, "corners": corners, "key": key, "analysis": analysis,
                      "executed_request_sha256": hashlib.sha256(probe_text.encode()).hexdigest()
                      if probe else key["request_sha256"]}
    return (results, circuit) if len(results) == len(VARIANTS) else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pdk-root")
    ap.add_argument("--probe", action="store_true",
                    help="run just the tt/27C/1.8V corner of each variant locally")
    ap.add_argument("--record", action="store_true", help="write the record (append-only)")
    ap.add_argument("--record-name", default="record.json")
    ap.add_argument("--regrade", metavar="RECORD", help="re-propagate a committed record's own measurements "
                    "through the current loop model into --record-name (no simulation)")
    ap.add_argument("--hosts", type=int, metavar="N", help="klt sim --hosts N, per variant")
    ap.add_argument("--ibias-total-ua", type=float, choices=(5.0, 10.0), default=5.0,
                    help="the block's one shared bias current: 5 (historical, default) or 10 "
                         "(DR-005 corrigendum 02); selects the matching decks and requests")
    ap.add_argument("--variant", choices=VARIANTS, action="append",
                    help="run only this variant (repeatable); the others are read from "
                         ".partials/, verified against the request, circuit and PDK")
    ap.add_argument("--from-partials", action="store_true",
                    help="simulate nothing: read all three variants from .partials/, verified "
                         "as for --variant")
    a = ap.parse_args()
    if a.from_partials and (a.variant or a.probe):
        ap.error("--from-partials excludes --variant and --probe")
    if a.regrade:
        rec = regrade_record(pathlib.Path(a.regrade), HERE / a.record_name)
        print(json.dumps(rec["summary"], indent=2))
        return 0
    pin = json.loads((REPO / "sim/pdk.json").read_text())
    root, _ = require_pinned_stamp(pin, a.pdk_root)
    out = HERE / a.record_name
    if refuse_existing_output(a.record, out):
        return 2
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="modulator-noise-"))
    ibias_a = mk.IBIAS_NEW_A if a.ibias_total_ua == 10.0 else mk.IBIAS_A
    x = mk.bias_suffix(ibias_a)
    loaded = run_variants(() if a.from_partials else a.variant or VARIANTS, x, a.probe, tmp, a.hosts, pin=pin, pdk_root=root)
    if loaded is None:
        return 1
    results, circuit = loaded
    reps = {v: results[v]["report"] for v in VARIANTS}
    full = {v: results[v]["corners"] for v in VARIANTS}
    k1 = k2 = drawn_ratio()
    poles, gain_sha = gain_poles()
    rows = {}
    for cid in sorted(expected_corners(a.probe)):
        rows[cid] = grade(full["q1"][cid]["m"], full["q2"][cid]["m"], full["clk"][cid]["m"],
                          k1, k2, poles.get(cid, 1.0), 1.0 / k1)
    summary = summarize(rows)
    print(json.dumps({"status": {v: reps[v].get("status") for v in VARIANTS}, **summary}, indent=2))
    if a.probe and not a.record:
        print(json.dumps(rows, indent=2))
        return 0
    off = [(cid, r[stage]["flicker_shape_closure_rel"]) for cid, r in rows.items()
           for stage in ("stage1", "stage2")
           if r[stage]["flicker_shape_closure_rel"] is None
           or abs(r[stage]["flicker_shape_closure_rel"]) > SHAPE_TOL]
    if off:
        print("REFUSE: the spot densities do not reproduce the measured grade-band "
              f"integral within {SHAPE_TOL:g} at {len(off)} stage/corner(s): "
              + "; ".join(f"{c} {s} {v}" for c, s, v in off), file=sys.stderr)
        return 1
    env = reps["q1"].get("environment", {})
    rec = {
        "fixture": ("Assembled-modulator noise bench (issue #143): design/modulator/modulator.spice "
                    f"with its OTA and comparator, at the assembled bias (the block's one {ibias_a * 1e6:g} uA ibias "
                    "shared by both OTAs' XMB1), held in the static phi2 integrate state for "
                    f"small-signal .noise over {mk.F_LO:g} Hz - {mk.F_HI:g} Hz read across each "
                    "integrator's Ci, plus a clocked transient for the loaded phi2 pulse and the "
                    "analog power; DR-002 full grid."),
        "source": "T",
        "result_kind": ("simulated (ngspice .noise and transient, transistor-level netlists of "
                        "design/modulator/modulator.spice, design/ota/ota_fd.spice and "
                        "design/modulator/comparator/comparator.spice; the clocked propagation is "
                        "the linear sampled-data loop of sim/bmodel/model.py with the drawn "
                        "coefficients, not a transistor-level transient-noise run). A simulated "
                        "number is never called measured."),
        "method": {
            "analysis": {v: results[v]["analysis"] for v in VARIANTS},
            "assembled_bias": (f"the block's single ibias of {ibias_a * 1e6:g} uA feeds one node that both "
                               "OTAs' XMB1 diodes share (design/modulator/modulator.spice), so each OTA "
                               f"is biased at about {ibias_a * 5e5:g} uA (standalone benches: 5 uA). "
                               "This bench feeds the modulator exactly that one current."),
            "read": ("each stage's noise is read as the differential voltage across its two Ci, "
                     "the accumulating per-cycle increment of sim/integrator-noise's `ampq`, and "
                     "referred to that stage's input by 1/k (k = drawn Cs/Ci), the same referral "
                     "the signal has."),
            "mechanisms": ("klt's native `noise.mechanism` form sums ngspice's per-generator "
                           "spectra into flicker (`1overf`) and thermal + shot (everything else); "
                           "each corner's completeness evidence (leaf power sum against "
                           "onoise_spectrum, unclassified generators) is gated at klt's own 1e-3."),
            "bands": {b: list(v) for b, v in (("grade", (mk.F0_HZ, mk.BW_HZ)),
                                               ("baseband", (mk.F_LO, mk.BW_HZ)),
                                               ("sub_nyquist", (mk.BW_HZ, mk.NYQ_HZ)),
                                               ("folded", (mk.NYQ_HZ, mk.F_HI)))},
            "integrator_leak": ("the loop pole p = A/(A+1) is taken per corner from the committed "
                                "OTA DC-gain record (sim/ota-gain/record.json, standalone 5 uA "
                                "bias); with finite gain a second-stage increment is not infinitely "
                                "suppressed at DC, which its 1/f integral is sensitive to."),
            "not_a_transient_noise_run": (
                "no transistor-level transient-noise simulation was run: resolving 1.2 Hz "
                "flicker needs seconds of transient at noise time steps. The sources and their "
                "bias are transistor-level; the clocked path is the linear loop model."),
        },
        "lines": {"from": "spec/decisions/DR-009-flicker-allocation.md (target column)",
                  "flicker_both_otas_V2": FLICKER_LINE_V2, "amplifier_thermal_and_shot_V2": AMP_THERMAL_LINE_V2,
                  "band_Hz": [lm.F0_HZ, lm.BW_HZ]},
        "loop": loop_record(k1, k2, gain_sha),
        "conditions": {**CONDITIONS, "ibias_uA": ibias_a * 1e6},
        **circuit,
        "pdk_pin": {"file": "sim/pdk.json", "open_pdks_revision": pin["open_pdks_revision"]},
        "ngspice": env.get("engine_version", "unknown"),
        "klt": klt_version(reps["q1"].get("provenance")),
        "engine_host": env.get("engine_host"),
        "remote": {v: reps[v].get("environment", {}).get("remote") for v in VARIANTS},
        "batch_receipt": {v: reps[v].get("batch_receipt") for v in VARIANTS},
        "request_sha256": {v: results[v]["key"]["request_sha256"] for v in VARIANTS},
        "deck_sha256": {v: results[v]["key"]["deck_sha256"] for v in VARIANTS},
        "summary": summary,
        **({"submit_override": o} if (o := {v: e for v in VARIANTS if (e := reps[v].get(
            "environment", {}).get("submit_override"))}) else {}),
        "corners": rows,
        "pass": all(not summary[k] for k in ("flicker_fail_corners", "flicker_unresolved_corners",
                                              "thermal_fail_corners", "thermal_unresolved_corners")),
    }
    apply_model_text(rec)
    if a.probe:
        # The full-grid request was not what ran: name it as the parent and bind
        # the one-corner request that was submitted.
        rec["grid_request_sha256"] = rec.pop("request_sha256")
        rec["executed_request_sha256"] = {v: results[v]["executed_request_sha256"] for v in VARIANTS}
        rec["fixture"] = rec["fixture"].replace("DR-002 full grid.", "tt/1.800V/27C only.")
        rec["scope"] = ("nominal only: tt/1.800V/27C, run locally; not the DR-002 grid and "
                        "no other process, supply or temperature is graded")
        rec["conditions"] = {**rec["conditions"], "corner_set": "nominal only (tt/1.800V/27C)"}
    if a.record:
        try:
            with out.open("x") as f:
                f.write(json.dumps(rec, indent=2) + "\n")
        except FileExistsError:
            refuse_existing_output(True, out)
            return 2
        print(f"wrote {out}", file=sys.stderr)
    return 0 if rec["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
