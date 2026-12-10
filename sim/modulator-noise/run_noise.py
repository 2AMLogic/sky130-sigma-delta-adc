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
import json
import math
import pathlib
import re
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
import make_request as mk  # noqa: E402
from settling_common import (grid_complete, join_continuations, klt_version,  # noqa: E402
                             measurements_present, refuse_existing_output,
                             require_pinned_stamp, run_klt, sha256)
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
VARIANTS = ("q1", "q2", "clk")
GAIN_RECORD = REPO / "sim/ota-gain/record.json"

FLICKER_LINE_V2 = 1.43e-10        # DR-009, both OTAs combined
AMP_THERMAL_LINE_V2 = 4.5e-10     # DR-009, both OTAs and their phi2 switches, once
FLICKER = "flicker"
COMPLETENESS_TOL = 1e-3           # klt's own: leaf power sum vs onoise_spectrum
SHAPE_TOL = 0.10                  # spot-derived spectrum vs the band integral
TAU_MARGIN = 3.0                  # aperture bound: tau taken this many times the derived value

Q_KEYS = ("nz_tot", "nz_bb", "nz_audio", "nz_grade", "nz_sub", "nz_fold",
          "nz_rms_trunc1", "nz_rms_trunc2", "trunc_vs_total_rms_rel",
          "nz_dens_100meg", "nz_dens_top", "nz_total_native", "total_vs_native_rel",
          "fl_grade", "fl_bb", "fl_sub", "fl_fold", "th_bb", "th_sub", "th_fold",
          *(f"fl_d{i:02d}" for i in range(1, len(mk.SPOT_HZ) + 1)),
          *(f"th_d{i:02d}" for i in range(1, len(mk.SPOT_HZ) + 1)))
CLK_KEYS = ("p_ana", "vdda_v")
CROSS_KEYS = {"phi2_half": ("x_phi2_half_rise", "x_phi2_half_fall"),
              "phi2_cond": ("x_phi2_cond_rise", "x_phi2_cond_fall")}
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


def stage_grade(m, stage, k1, k2, pole, referral_v):
    """One stage's increments referred to the converter input and propagated."""
    g = referral_v ** 2
    band = {b: m[b]["value"] ** 2 for b in BANDS}
    # Spot densities as measured at the Ci probe, referred like the band
    # integral (times the referral), so the two are the same spectrum.
    spots_fl = [(hz, m[f"fl_d{i:02d}"]["value"] * referral_v) for i, hz in enumerate(mk.SPOT_HZ, 1)]
    fl_base, fl_closure = lm.shaped(spots_fl, band["fl_grade"] * g, stage, k1, k2, pole)
    fl_fold = lm.white_shaped(band["fl_fold"] * g, stage, k1, k2, pole)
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
        "thermal_baseband_in_V2": th_base,
        "thermal_folded_in_V2": th_fold,
        "thermal_in_V2": (th_base + th_fold) if th_base is not None else None,
        "flicker_shape_closure_rel": fl_closure,
        "thermal_shape_flat_rel": _flatness(m, "th_d"),
        # The dominant closed-loop time constant, from the stage's own thermal
        # spectrum: its flat density squared over four times the power above
        # fs/2 is 1/(4*ENBW), the tau of a single-pole response.
        "tau_cl_s": closed_loop_tau(band["th_fold"], m["th_d10"]["value"]),
        "leaves": {"fl_grade": leaf_summary(m["fl_grade"]), "fl_fold": leaf_summary(m["fl_fold"]),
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

    The only node both OTAs share is `ibias`, so the only sources reaching
    the output through both stages are the two `XMB1` diodes on it. Their
    power is measured at each stage's probe, in the same three bands the grade
    uses; the path signs are not measured, so the coherent sum is bounded by
    the worst case (equal signs at the output): for a source reaching the
    output with P1 through stage 1 and P2 through stage 2, at most
    (sqrt(P1) + sqrt(P2))^2 instead of P1 + P2, i.e. an excess of
    2*sqrt(P1*P2). Each stage's band power is scaled by the share of that
    band's power the propagation actually delivers (the stage-2 weight is not
    unity: it is the ratio of the shaped in-band power to the band integral).
    """
    def delivered(st, band, key):
        return st[key] / (st["measured_V2"][band] * st["referral_v"] ** 2)

    out = {}
    for tag, band, keys in (("flicker", "fl_grade", ("flicker_baseband_in_V2",) * 2),
                            ("flicker", "fl_fold", ("flicker_folded_in_V2",) * 2),
                            ("thermal", "th_fold", ("thermal_folded_in_V2",) * 2)):
        l1, l2 = s1["leaves"][band] or {}, s2["leaves"][band] or {}
        names = set(l1.get("shared_bias_leaves_V2", {})) | set(l2.get("shared_bias_leaves_V2", {}))
        # A leaf missing from one stage's list is at most that list's smallest entry.
        cap = {1: l1.get("smallest_listed_leaf_V2"), 2: l2.get("smallest_listed_leaf_V2")}
        g = s1["referral_v"] ** 2
        for n in sorted(names):
            a = {st: (l.get("shared_bias_leaves_V2") or {}).get(n) for st, l in ((1, l1), (2, l2))}
            a[1] = a[1] if a[1] is not None else cap[1]
            a[2] = a[2] if a[2] is not None else cap[2]
            if not a[1] or not a[2]:
                continue
            p1 = a[1] * g * delivered(s1, band, keys[0])
            p2 = a[2] * g * delivered(s2, band, keys[0])
            out.setdefault(tag, 0.0)
            out[tag] += 2.0 * math.sqrt(p1 * p2)
    return {"flicker_V2": out.get("flicker", 0.0), "thermal_V2": out.get("thermal", 0.0)}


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
    aperture = widths["phi2_cond"]["width_s"]
    taus = [x for x in (s1["tau_cl_s"], s2["tau_cl_s"]) if x is not None]
    tau_bound = TAU_MARGIN * max(taus) if taus else None
    shared = shared_bias_bound(s1, s2)
    fl = s1["flicker_in_V2"] + s2["flicker_in_V2"]
    th = s1["thermal_in_V2"] + s2["thermal_in_V2"]
    g = referral_v ** 2
    m1 = s1["measured_V2"]
    over = lm.aperture_over_count(aperture, tau_bound)
    return {
        "stage1": s1, "stage2": s2,
        "aperture": {"phi2_loaded_widths": widths,
                     "nominal_phase_s": mk.TPER / 2.0,
                     "tau_cl_bound_s": tau_bound,
                     "tau_margin": TAU_MARGIN,
                     "static_integral_over_count_bound": over},
        "shared_bias_cross_term_bound": shared,
        "grade": {
            "flicker_V2": fl, "flicker_line_V2": FLICKER_LINE_V2,
            "flicker_margin_db": _db(FLICKER_LINE_V2, fl),
            "flicker_pass": fl <= FLICKER_LINE_V2,
            "flicker_stage1_V2": s1["flicker_in_V2"], "flicker_stage2_V2": s2["flicker_in_V2"],
            "flicker_with_cross_term_bound_V2": fl + shared["flicker_V2"],
            "thermal_V2": th, "thermal_line_V2": AMP_THERMAL_LINE_V2,
            "thermal_margin_db": _db(AMP_THERMAL_LINE_V2, th),
            "thermal_pass": th <= AMP_THERMAL_LINE_V2,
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
        "p_ana_W": clk["p_ana"]["value"],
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

    def fails(key):
        return sorted(cid for cid, r in rows.items() if r["grade"].get(key) is False)

    def max_of(fn):
        vals = [fn(r) for r in rows.values()]
        vals = [v for v in vals if v is not None]
        return max(vals) if vals else None

    f_fail, t_fail = fails("flicker_pass"), fails("thermal_pass")
    return {
        "corner_count": len(rows),
        "flicker_line_V2": FLICKER_LINE_V2, "thermal_line_V2": AMP_THERMAL_LINE_V2,
        "flicker_V2_range": grade_span("flicker_V2"), "flicker_margin_db_range": grade_span("flicker_margin_db"),
        "flicker_fail_corners": f_fail, "flicker_pass_count": len(rows) - len(f_fail),
        "thermal_V2_range": grade_span("thermal_V2"), "thermal_margin_db_range": grade_span("thermal_margin_db"),
        "thermal_fail_corners": t_fail, "thermal_pass_count": len(rows) - len(t_fail),
        "flicker_stage1_V2_range": grade_span("flicker_stage1_V2"),
        "flicker_stage2_over_stage1_range": ratio_span("flicker"),
        "thermal_stage2_over_stage1_range": ratio_span("thermal"),
        "flicker_folded_in_V2_range": stage_sum("flicker_folded_in_V2"),
        "shared_bias_cross_term_bound_max_V2": max_of(
            lambda r: r["shared_bias_cross_term_bound"]["flicker_V2"]
            + r["shared_bias_cross_term_bound"]["thermal_V2"]),
        "phi2_cond_width_s_range": _span([
            (r["aperture"]["phi2_loaded_widths"]["phi2_cond"]["width_s"], cid) for cid, r in rows.items()
            if r["aperture"]["phi2_loaded_widths"]["phi2_cond"]["width_s"] is not None]),
        "aperture_over_count_bound_max": max_of(lambda r: r["aperture"]["static_integral_over_count_bound"]),
        "p_ana_W_range": _span([(r["p_ana_W"], cid) for cid, r in rows.items()]),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pdk-root")
    ap.add_argument("--probe", action="store_true", help="one tt/27C/1.8V corner of each variant, local, no record")
    ap.add_argument("--record", action="store_true", help="write the record (append-only)")
    ap.add_argument("--record-name", default="record.json")
    ap.add_argument("--hosts", type=int, metavar="N", help="klt sim --hosts N, per variant")
    a = ap.parse_args()
    pin = json.load(open(REPO / "sim/pdk.json"))
    root, stamp = require_pinned_stamp(pin, a.pdk_root)
    out = HERE / a.record_name
    if refuse_existing_output(a.record, out):
        return 2
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="modulator-noise-"))
    reps, sets = {}, {}
    for v in VARIANTS:
        res = run_klt(HERE / f"request_{v}.json", a.probe, tmp, v, HERE / f"probe_request_{v}.json",
                      artifacts_dir=None if a.probe else ARTIFACTS, keys=KEYS[v],
                      hosts=None if a.probe else a.hosts)
        if res is None:
            print(f"REFUSE: variant {v} returned no usable report", file=sys.stderr)
            return 1
        reps[v], sets[v] = res
    full = {v: extract(reps[v]) for v in VARIANTS}
    bad = [(v, *b) for v in VARIANTS for b in corners_ok(full[v])]
    if bad:
        for v, cid, why in bad:
            print(f"REFUSE: {v} {cid}: {why}", file=sys.stderr)
        return 1
    k1 = k2 = drawn_ratio()
    poles, gain_sha = gain_poles()
    rows = {}
    for cid in sorted(sets["q1"]):
        if cid not in sets["q2"] or cid not in sets["clk"]:
            continue
        rows[cid] = grade(full["q1"][cid]["m"], full["q2"][cid]["m"], full["clk"][cid]["m"],
                          k1, k2, poles.get(cid, 1.0), 1.0 / k1)
    summary = summarize(rows)
    print(json.dumps({"status": {v: reps[v].get("status") for v in VARIANTS}, **summary}, indent=2))
    if a.probe:
        print(json.dumps(rows, indent=2))
        return 0
    if not grid_complete([sets[v] for v in VARIANTS]) or not measurements_present(
            [sets["q1"], sets["q2"]], key="nz_tot") or not measurements_present([sets["clk"]], key="p_ana"):
        return 1
    off = [(cid, r[stage]["flicker_shape_closure_rel"]) for cid, r in rows.items()
           for stage in ("stage1", "stage2")
           if r[stage]["flicker_shape_closure_rel"] is None
           or abs(r[stage]["flicker_shape_closure_rel"]) > SHAPE_TOL]
    if off:
        print("REFUSE: the spot densities do not reproduce the measured grade-band "
              f"integral within {SHAPE_TOL:g} at {len(off)} stage/corner(s): "
              + "; ".join(f"{c} {s} {v:+.3f}" for c, s, v in off), file=sys.stderr)
        return 1
    env = reps["q1"].get("environment", {})
    rec = {
        "fixture": ("Assembled-modulator noise bench (issue #143): design/modulator/modulator.spice "
                    "with its OTA and comparator, at the assembled bias (the block's one 5 uA ibias "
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
            "analysis": {v: json.load(open(HERE / f"request_{v}.json"))["analysis"] for v in VARIANTS},
            "assembled_bias": ("the block's single ibias of 5 uA feeds one node that both OTAs' "
                               "XMB1 diodes share (design/modulator/modulator.spice), so each OTA "
                               "is biased at about 2.5 uA, half of the standalone benches' 5 uA. "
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
            "propagation": (
                "each stage's increments go through the clocked loop (loop_model.py): a first-"
                "stage increment is converter-input-referred through the STF, a second-stage one "
                "through (z-p)/(k1*k2), a first-order high pass. Slow 1/f noise keeps its measured "
                "spectrum below fs/2 and is integrated against that weight (ten spot densities "
                "across the band, log-log interpolated, scaled to the measured band integral; the "
                "unscaled residual is reported as flicker_shape_closure_rel and gated at "
                f"{SHAPE_TOL:g}); only source power above fs/2 folds, landing white at 1/OSR "
                "through the same weight. The decimator enters at unity passband weight (row 8 "
                "bounds its ripple to 0.1 dB), which can only over-state the result."),
            "shared_bias": ("the only node both OTAs share is ibias, so the only sources with a "
                            "path through both stages are the two XMB1 diodes. Their power is "
                            "measured at each stage; the path signs are not, so the coherent sum "
                            "is bounded by the worst case (equal signs at the output) and the "
                            "excess over the incoherent sum is reported as "
                            "shared_bias_cross_term_bound, not added to the grade."),
            "aperture": ("the loaded phi2 pulse width is measured per corner at half supply and "
                         "at 1.3 V (about vcm + Vth of the lvt NMOS phi2 switches, where the "
                         "integrate branch starts to conduct). The static `.noise` integral is "
                         "the steady-state small-signal variance; a loop with time constant tau "
                         "reaches 1 - exp(-2T/tau) of it T after it closes. Per stage and corner, "
                         "tau is derived from the stage's own thermal spectrum (flat density "
                         "squared over four times the power above fs/2 = 1/(4*ENBW), the tau of a "
                         "single-pole response; at the anchor 7.7 ns, matching the linear part of "
                         "the settling step at the same bias), taken times "
                         f"{TAU_MARGIN:g} as the bound, with the shorter, conduction-level width."),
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
        "loop": {"k1": k1, "k2": k2, "pole_source": "sim/ota-gain/record.json dc_gain_v_per_v",
                 "gain_record_sha256": gain_sha, "loop_model_sha256": sha256(HERE / "loop_model.py")},
        "leaves_out": [
            "the clocked path is the linear sampled-data loop with drawn coefficients, not extracted "
            "from the transistor-level converter: no transistor-level transient-noise or "
            "perturbation run confirms the STF or the second-stage shaping at the assembled bias",
            "the decimator's own response is not re-derived: unity passband weight (row 8's 0.1 dB "
            "ripple bound), and its stopband is assumed to reject everything outside 0..fout/2",
            "large-signal operation: the static phi2 read is small-signal about one operating "
            "point, so slew-limited phases and signal-dependent transconductance are not in it",
            "mismatch: nominal grid, no Monte Carlo, so a tail or bias device's noise stays "
            "common-mode inside an OTA; mismatch would let part of it reach the differential output",
            "reference and bias noise at the boundary (DR-005: ideal and noiseless), clock jitter, "
            "comparator and clkgen noise graded here only as they appear at the two Ci probes",
            "layout parasitics (DR-001 item 4, post-layout)",
        ],
        "conditions": {"vcm_V": 0.9, "vrefp_V": 1.5, "vrefn_V": 0.3, "ibias_uA": 5,
                       "vin_diff_V": 0.06, "corner_set": "DR-002 full grid, 5 process x 3 T x 3 Vdda"},
        "pdk_sources_stamp": stamp,
        "pdk_pin": {"file": "sim/pdk.json", "open_pdks_revision": pin["open_pdks_revision"]},
        "ngspice": env.get("engine_version", "unknown"),
        "klt": klt_version(reps["q1"].get("provenance")),
        "engine_host": env.get("engine_host"),
        "remote": {v: reps[v].get("environment", {}).get("remote") for v in VARIANTS},
        "batch_receipt": {v: reps[v].get("batch_receipt") for v in VARIANTS},
        "request_sha256": {v: sha256(HERE / f"request_{v}.json") for v in VARIANTS},
        "deck_sha256": {v: sha256(HERE / f"modulator_noise_{v}.cir") for v in VARIANTS},
        "modulator_netlist_sha256": sha256(REPO / "design/modulator/modulator.spice"),
        "ota_netlist_sha256": sha256(REPO / "design/ota/ota_fd.spice"),
        "comparator_netlist_sha256": sha256(REPO / "design/modulator/comparator/comparator.spice"),
        "summary": summary,
        "corners": rows,
        "pass": all(not summary[k] for k in ("flicker_fail_corners", "thermal_fail_corners")),
    }
    if a.record:
        out.write_text(json.dumps(rec, indent=2) + "\n")
        print(f"wrote {out}", file=sys.stderr)
    return 0 if rec["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
