#!/usr/bin/env python3
"""Grade the effect of stage-specific settling against the DR-001 long T record."""

import argparse
import json
import math
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import run
import xcheck


def grade(corner, samples, transfer=None):
    b = run.xcheck_samples(samples, corner["params"], stage_transfer=transfer)
    entry = xcheck.compare_samples(
        corner, b, samples, long=True, stage_transfer=transfer
    )
    legs = entry["legs"]
    sndr = legs["sndr_inband_3db"]
    ensemble = sndr["seed_ensemble"]
    return {
        "b_seed1_sndr_db": sndr["b"],
        "t_sndr_db": sndr["t"],
        "seed1_delta_db": sndr["b"] - sndr["t"],
        "ensemble_delta_db": ensemble["delta_signed_db"],
        "seeds_within_3db": ensemble["within_3db"],
        "sndr_verdict": ensemble["verdict"],
        "span_10pct": legs["span_10pct"],
        "duty_0p05": legs["duty_0p05"],
    }


def transfer_fraction(point):
    # err_phase uses the simulator's full precision. Recover the sign lost by
    # its abs() so an overshoot does not become an equal-sized attenuation.
    required = (
        "end_ripple_rel",
        "step_err_vs_ideal",
        "err_phase",
        "vod_end",
        "vod_phase",
        "step_dv",
    )
    if any(point.get(k) is None or not math.isfinite(point[k]) for k in required):
        raise ValueError("missing or nonfinite settling measurement")
    if (
        not 0 <= point["end_ripple_rel"] <= 1e-3
        or not 0 <= point["step_err_vs_ideal"] <= 0.05
    ):
        raise ValueError("settled-step reference failed a validity gate")
    error = point["err_phase"]
    if error < 0 or point["step_dv"] == 0:
        raise ValueError("missing or invalid aperture error")
    direction = (point["vod_end"] - point["vod_phase"]) * point["step_dv"]
    return 1.0 - math.copysign(error, direction)


def compare(settling_path, nominal_only):
    settling = json.loads(settling_path.read_text())
    baseline_path = HERE / "xcheck-record-long-dc-excluded.json"
    baseline = json.loads(baseline_path.read_text())
    tpath = xcheck.T_RECORDS[True]
    transient = json.loads(tpath.read_text())
    conditions = settling["conditions"]
    if (
        2 * conditions["ibias_uA"] != transient["boundary"]["ibias_uA"]
        or conditions["sample_after_phi2_midedge_ns"] != 97.66
    ):
        raise ValueError(
            "settling record must match the shared bias and 97.66 ns aperture"
        )
    if (
        settling["ota_netlist_sha256"] != transient["ota_netlist_sha256"]
        or settling["pdk_sources_stamp"] != transient["pdk_sources_stamp"]
        or settling["integrator_netlist_sha256"]
        != run._sha256(run.REPO / "design/integrator/integrator.spice")
        or transient["modulator_netlist_sha256"]
        != run._sha256(run.REPO / "design/modulator/modulator.spice")
    ):
        raise ValueError(
            "settling and long T samples must match the characterized netlists and PDK"
        )

    anchors = {row["corner_id"] for row in baseline["corners"]}
    wanted = {"tt/1.800V/27C"} if nominal_only else anchors
    for stage in ("int1", "int2"):
        missing = wanted.difference(settling["variants"][stage]["corners"])
        if missing:
            raise ValueError(f"{stage}: missing settling corners: {sorted(missing)}")

    rows = {}
    for old in baseline["corners"]:
        cid = old["corner_id"]
        corner_path = run.REPO / old["corner_params_file"]
        samples_path = run.REPO / old["t_samples_file"]
        if xcheck.sha256(samples_path) != old["t_samples_sha256"]:
            raise ValueError(f"{cid}: inputs have drifted from the long cross-check")
        corner = run.load_corner(corner_path)
        samples = json.loads(samples_path.read_text())
        before = grade(corner, samples)
        original = old["legs"]["sndr_inband_3db"]
        # The corner wrappers acquired new comparator source citations after
        # the long record. Verify numerical reproduction and stamp today's wrapper.
        if (
            not all(
                math.isclose(
                    before["ensemble_delta_db"][k],
                    original["seed_ensemble"]["delta_signed_db"][k],
                    abs_tol=1e-6,
                )
                for k in ("min", "max")
            )
            or before["sndr_verdict"] != original["verdict"]
            or before["seeds_within_3db"] != original["seed_ensemble"]["within_3db"]
            or abs(before["seed1_delta_db"] - (original["b"] - original["t"])) > 1e-6
        ):
            raise ValueError(f"{cid}: failed to reproduce the baseline")
        row = rows[cid] = {
            "corner_params_sha256": xcheck.sha256(corner_path),
            "before": before,
            "after": None,
        }
        if nominal_only and cid != "tt/1.800V/27C":
            row["reason"] = "outside nominal-only settling probe"
            continue
        points = [
            settling["variants"][stage]["corners"][cid] for stage in ("int1", "int2")
        ]
        try:
            transfer = [transfer_fraction(p) for p in points]
        except ValueError as exc:
            row["reason"] = str(exc)
            continue
        row["stage_transfer_int1_int2"] = transfer
        row["after"] = grade(corner, samples, transfer)

    return {
        "result_kind": "simulated, model B versus transistor-level samples",
        "scope": "nominal only" if nominal_only else "seven DR-002 anchors",
        "method": "Replace the common settling factor with each stage's signed transfer at 97.66 ns. "
        "The fixed factors describe one 0.9 V differential step. Stage 2 uses the 1.1 pF "
        "load bound. This sensitivity does not model how slew varies with step amplitude.",
        "estimator": "DR-001 corrigendum 01, 4096 clocks, nominal -6 dBFS, 15 kHz, 4-term Blackman-Harris, "
        "1250 Hz/bin, noise bins 5..7, signal bins 8..16, 3 dB gate at seeds 1..20",
        "ibias_uA_per_ota": conditions["ibias_uA"],
        "input_sha256": {
            xcheck.rel_path(p): xcheck.sha256(p)
            for p in (baseline_path, tpath, settling_path)
        },
        **run.code_state(extra=(HERE / "xcheck.py", Path(__file__))),
        "numpy": run.np.__version__,
        "corners": rows,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--settling-record", required=True, type=Path)
    parser.add_argument(
        "--nominal-only", action="store_true", help="grade only tt from a nominal probe"
    )
    parser.add_argument(
        "--record", required=True, type=Path, help="new append-only output"
    )
    args = parser.parse_args()
    run.write_record(args.record, compare(args.settling_record, args.nominal_only))
