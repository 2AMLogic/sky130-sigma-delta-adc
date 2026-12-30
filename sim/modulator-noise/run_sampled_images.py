#!/usr/bin/env python3
"""Refer the measured held spectra through ideal polyphase sampling (issue #533).

This is a comparison model. It assumes a frozen integrate-phase transfer at
each aperture. The clocked device transfer and charge injected at the edges
are not inferred from the two stationary small-signal noise runs.
"""
import argparse
import json
import math
from pathlib import Path
import re
import sys

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import loop_model as lm
from make_request import F_HI, F_LO, PTS_PER_DECADE
import run_held_noise as held
import run_noise as bench
from chop_fixture import CHOP_MODULATOR, GROUPS, run_staged_case
from settling_common import grid_corner_keys, sha256


def source_group(name):
    if ".xota.xmb1." in name:
        return "shared_bias"
    device = re.search(r"\.xmod\.xi1\.xota\.(\w+)\.", name)
    if device:
        name = device[1].upper()
        for group, devices in GROUPS.items():
            if name in devices:
                return group
        if name in ("XMNC1", "XMNC2", "XMPC1", "XMPC2"):
            return "cascodes"
        if re.fullmatch(r"X[IO][0-3][NP]", name):
            return "commutators"
    return "other"


def collect_spectra(waveform):
    names = [v["name"] for v in waveform["variables"]]
    data = np.asarray(waveform["points"], dtype=float).T
    freq, total = data[names.index("frequency")], data[names.index("onoise_spectrum")]**2
    bins = 1 + round(PTS_PER_DECADE * math.log10(F_HI / F_LO))
    expected = np.geomspace(F_LO, F_HI, bins)
    if (freq.shape != expected.shape or not np.allclose(freq, expected, rtol=1e-6, atol=0)
            or not np.isfinite(total).all() or not np.all(total > 0)):
        raise ValueError("incomplete or nonfinite native noise spectrum")
    from klayout_tools.sim_noise_leaves import classify_leaves

    spectra = {}
    for leaf in classify_leaves(names):
        power = data[leaf.index]**2
        if not np.isfinite(power).all():
            raise ValueError(f"nonfinite source spectrum for {leaf.name}")
        if not power.any():
            continue
        key = (leaf.mechanism or "unclassified", source_group(leaf.name))
        if key not in spectra:
            spectra[key] = np.zeros_like(freq)
        spectra[key] += power
    err = float(np.max(np.abs(sum(spectra.values()) / total - 1.0)))
    unknown = sum(p for (m, _), p in spectra.items() if m == "unclassified")
    unmatched = float(np.max(unknown / total))
    if max(err, unmatched) > bench.COMPLETENESS_TOL:
        raise ValueError(f"noise-spectrum closure {err:g}, unclassified fraction {unmatched:g}")
    return freq, spectra, {"leaf_sum_max_relative_error": err, "max_unclassified_power_fraction": unmatched}


def image_weights(freq, stage, k, pole, shifted, band_bins=257):
    """Linear functionals on measured PSD bins for direct and folded images.

    Interpolate PSD linearly in log frequency. Each positive frequency
    nearest an integer (stationary) or half-integer (alternating) multiple
    of fs contributes both sidebands. The zero-centred term occurs once.
    """
    f = np.geomspace(lm.F0_HZ, lm.BW_HZ, band_bins)
    df = np.diff(f)
    weights = np.r_[df[0], df[:-1] + df[1:], df[-1]] * 0.5
    weights *= [lm.weight(float(x), stage, k, k, pole) / k**2 for x in f]
    centres = np.arange(0.5 if shifted else 1.0, freq[-1] / lm.FS_HZ + 1.0) * lm.FS_HZ
    log_grid = np.log(freq)
    direct, images = np.zeros_like(freq), np.zeros_like(freq)

    def deposit(target, frequencies, weight):
        valid = frequencies[(frequencies >= freq[0]) & (frequencies <= freq[-1])]
        logs = np.log(valid)
        j = np.clip(np.searchsorted(log_grid, logs) - 1, 0, len(freq) - 2)
        frac = (logs - log_grid[j]) / (log_grid[j + 1] - log_grid[j])
        target += weight * (np.bincount(j, 1.0 - frac, minlength=len(freq))
                            + np.bincount(j + 1, frac, minlength=len(freq)))

    for i, x in enumerate(f):
        if not shifted:
            deposit(direct, f[i:i+1], weights[i])
        deposit(images, centres - x, weights[i])
        deposit(images, centres + x, weights[i])
    return direct, images


def reduced(waveform, stage, state, k, pole):
    freq, spectra, closure = collect_spectra(waveform)
    direct, ordinary = image_weights(freq, stage, k, pole, shifted=False)
    _, alternating = image_weights(freq, stage, k, pole, shifted=True)
    rows = {"thermal": {}, "flicker": {}}
    for (mech, group), psd in sorted(spectra.items()):
        if mech not in rows:
            continue
        if stage == 1 and state != "reference" and group in (*GROUPS, "cascodes"):
            shifted = 1.0
        elif stage == 1 and state != "reference" and group == "commutators":
            # Each physical switch conducts in one orientation. A half-duty
            # mask gives equal direct/shifted PSD for a pair of matched banks.
            shifted = 0.5
        else:
            shifted = 0.0
        bb = float(direct @ psd)
        even = float(ordinary @ psd)
        odd = float(alternating @ psd)
        ideal = (1.0 - shifted) * (bb + even) + shifted * odd
        rows[mech][group] = {"stationary_baseband_V2": bb, "integer_images_V2": even,
                             "half_integer_images_V2": odd, "ideal_shifted_fraction": shifted,
                             "model_input_V2": ideal}
    return {"frequency_points": len(freq), "sweep_Hz": [float(freq[0]), float(freq[-1])],
            "first_stage_leak_pole": pole, "closure": closure, "groups": rows,
            "model_input_V2": {m: sum(g["model_input_V2"] for g in groups.values()) for m, groups in rows.items()}}


def combine(files):
    runs, identities = {}, {}
    for path in files:
        rec = json.loads(path.read_text())
        key = (rec["state"], rec["stage"])
        if key in runs:
            raise ValueError(f"duplicate spectrum for {key}")
        runs[key] = rec
        identities[f"{key[0]}_stage{key[1]}"] = {"file": path.name, "sha256": sha256(path)}
    expected = {(s, n) for s in ("reference", "straight", "crossed") for n in (1, 2)}
    if set(runs) != expected:
        raise ValueError("six spectra for both stages and all three circuits are required")
    base = runs["reference", 1]
    expected_ids = {"nominal only": {"tt/1.800V/27C"},
                    "DR-002 45-corner grid": {f"{p}/{v:.3f}V/{t:g}C" for p, v, t in grid_corner_keys()}}
    if set(base["corners"]) != expected_ids.get(base["corner_set"]):
        raise ValueError("corner identities differ from the stated coverage")
    for (state, _), rec in runs.items():
        fields = ("pdk_sources_stamp", "gain_record_sha256", "Cs_over_Ci", "shared_bias_uA", "corner_set", "method")
        paths = dict(bench.NETLISTS)
        if state != "reference":
            paths["modulator_netlist_sha256"] = CHOP_MODULATOR
        if (any(base[k] != rec[k] for k in fields) or rec["corners"].keys() != base["corners"].keys()
                or rec["model_netlists"] != {p: sha256(bench.REPO / p) for p in paths.values()}):
            raise ValueError("unmatched PDK, pole, bias, corner coverage, circuit or propagation")
    rows = {}
    for cid in base["corners"]:
        row = {}
        for mech, line in (("flicker", bench.FLICKER_LINE_V2), ("thermal", bench.AMP_THERMAL_LINE_V2)):
            variants = {}
            for name, states in (("reference", ("reference",)), ("candidate", ("straight", "crossed"))):
                powers, shared = [], []
                for n in (1, 2):
                    stages = [runs[state, n]["corners"][cid] for state in states]
                    powers.append(sum(r["model_input_V2"][mech] for r in stages) / len(stages))
                    shared.append(sum(r["groups"][mech].get("shared_bias", {}).get("model_input_V2", 0)
                                      for r in stages) / len(stages))
                # Cauchy bounds on the covariance of the two stage-equivalent
                # input sequences. The all-source bound also covers coupling
                # through paths besides the two named XMB1 bias diodes.
                cross = 2 * math.sqrt(powers[0] * powers[1])
                estimate = sum(powers)
                if not math.isfinite(estimate) or min(powers) <= 0:
                    raise ValueError(f"invalid {name} {mech} source power at {cid}")
                variants[name] = {"stage1_V2": powers[0], "stage2_V2": powers[1],
                                  "uncorrelated_sum_V2": estimate,
                                  "margin_dB": 10 * math.log10(line / estimate),
                                  "xmb1_cross_term_bound_V2": 2 * math.sqrt(shared[0] * shared[1]),
                                  "all_source_covariance_interval_V2": [estimate - cross, estimate + cross]}
            row[mech] = {**variants, "allocation_V2": line,
                         "change_dB": 10 * math.log10(variants["candidate"]["uncorrelated_sum_V2"]
                                                       / variants["reference"]["uncorrelated_sum_V2"]),
                         "converter_verdict": "unresolved"}
        # Sensitivity to the named 30 dB design target, at fixed folded
        # power. This neither assumes the clocked circuit attains the target
        # nor uses two test frequencies to fill in an unmeasured band.
        group_bb = sum(runs[s, 1]["corners"][cid]["groups"]["flicker"][g]["stationary_baseband_V2"]
                       for s in ("straight", "crossed") for g in GROUPS) / 2
        row["flicker"]["three_groups_baseband_V2_if_stationary"] = group_bb
        row["flicker"]["model_V2_with_30dB_baseband_residual"] = (
            row["flicker"]["candidate"]["uncorrelated_sum_V2"] + group_bb * 1e-3)
        rows[cid] = row
    return {"method": base["method"], "corner_set": base["corner_set"], "shared_bias_uA": base["shared_bias_uA"],
            "pdk_sources_stamp": base["pdk_sources_stamp"], "input_records": identities,
            "loop": bench.loop_record(base["Cs_over_Ci"], base["Cs_over_Ci"], base["gain_record_sha256"]),
            "reducer_sha256": sha256(Path(__file__)), "passband_quadrature_points": 257, "corners": rows,
            "limitations": ["Ideal sign reversal of the input/current-source pairs and cascodes.",
                            "Half-duty point sampling of commutator noise. Held spectra omit switching transients.",
                            "The drawn loop coefficients and reference leak pole are common to both designs.",
                            "The covariance interval describes the model. Clocked noise budgets remain unresolved."]}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--state", choices=("reference", "straight", "crossed"))
    mode.add_argument("--combine", type=Path, nargs=6, metavar="RECORD",
                      help="compare six existing stage/orientation records")
    ap.add_argument("--stage", choices=(1, 2), type=int)
    ap.add_argument("--probe", action="store_true")
    ap.add_argument("--pdk-root")
    ap.add_argument("--hosts", type=int)
    ap.add_argument("--output", type=Path, required=True)
    a = ap.parse_args()
    if a.output.exists():
        ap.error(f"record already exists: {a.output}")
    if a.combine:
        if a.stage or a.probe or a.hosts or a.pdk_root:
            ap.error("--combine reads completed records and takes only an output path")
        result = combine(a.combine)
        with a.output.open("x") as f:
            json.dump(result, f, indent=2, allow_nan=False)
            f.write("\n")
        return 0
    if not a.stage:
        ap.error("--stage is required with --state")
    paths = dict(bench.NETLISTS)
    if a.state != "reference":
        paths["modulator_netlist_sha256"] = CHOP_MODULATOR
    # A common pole isolates the spectral/commutation change in this matched
    # comparison. The stage-one referral is independent of the pole.
    poles, gain_sha = bench.gain_poles()
    k = bench.drawn_ratio()
    body, req = held.inputs(a.stage, a.state, None)
    req["options"].update(waveforms=True, keep_artifacts=True, waveform_max_bytes=128 * 1024**2)
    tag = f"sampled-images-q{a.stage}-{a.state}"

    def read(rep):
        if bad := bench.corners_ok(bench.extract(rep)):
            raise ValueError(f"native held-spectrum gates failed: {bad[:4]}")
        rows = {}
        for corner in rep["corners"]:
            cid = corner["corner_id"]
            artifact = corner.get("artifacts", {}).get("waveform_spectrum")
            if not artifact or not Path(artifact).is_file():
                raise ValueError(f"{cid} missing native waveform_spectrum")
            wave = json.loads(Path(artifact).read_text())
            row = reduced(wave, a.stage, a.state, k, poles[cid])
            row["spectrum_sha256"] = sha256(Path(artifact))
            rows[cid] = row
        return rows

    try:
        _, _, rec = run_staged_case(HERE, a, tag, req, body, paths.values(), read_artifacts=read)
    except ValueError as exc:
        print(f"REFUSE: {exc}", file=sys.stderr)
        return 1
    rec.pop("pass")
    rec.update(method="Ideal sign commutation of held spectra, point-sampled, DR-009 loop and decimator",
               qualification="unresolved", shared_bias_uA=10, Cs_over_Ci=k, gain_record_sha256=gain_sha,
               state=a.state, stage=a.stage,
               corner_set="nominal only" if a.probe else "DR-002 45-corner grid")
    with a.output.open("x") as f:
        json.dump(rec, f, indent=2, allow_nan=False)
        f.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
