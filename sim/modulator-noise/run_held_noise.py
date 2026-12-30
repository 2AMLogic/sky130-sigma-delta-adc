#!/usr/bin/env python3
"""Compare one held chopper orientation to the #539 assembled noise record.

Run with --probe for TT or submit the original DR-002 grid on the batch fleet.
These are static phi2 spectra across Ci. No sampled-noise grade is assigned.
"""
import argparse
import json
import math
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import run_noise as bench
from make_request import IBIAS_NEW_A, deck_text, variant_request
from chop_fixture import CHOP_MODULATOR, chopped_modulator, run_staged_case
from settling_common import sha256

BASELINE = HERE / "record-i539-ib10u.json"

BANDS = ("fl_grade", "fl_fold", "th_bb", "th_fold", "nz_tot")


def inputs(stage, straight):
    v = f"q{stage}"
    body = chopped_modulator(deck_text(v, IBIAS_NEW_A))
    # Force the legal stored bit at DC. As for the four existing Lf in the
    # fixture, this inductor is open to small signal throughout the sweep.
    # The latch, drivers, switch resistances and their noise remain in circuit.
    rail = "vdda" if straight else "0"
    body += f"Lstate xmod.xi1.xota.xch.sh {rail} 1e12\n"
    req = variant_request(v, IBIAS_NEW_A)
    return body, req


def compare(row, old, stage):
    m = row["m"]
    source = old[f"stage{stage}"]["measured_V2"]
    held = {k: m[k]["value"]**2 for k in BANDS}
    if not all(math.isfinite(x) and x > 0 for x in held.values()):
        raise ValueError("invalid noise power")
    return {"held_Ci_V2": held, "baseline_Ci_V2": {k: source[k] for k in BANDS},
            "change_dB": {k: 10 * math.log10(value / source[k]) for k, value in held.items()},
            "leaves": {k: bench.leaf_summary(m[k]) for k in ("fl_grade", "fl_fold", "th_fold")}}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--stage", type=int, choices=(1, 2), default=1)
    ap.add_argument("--state", choices=("straight", "crossed"), required=True)
    ap.add_argument("--probe", action="store_true", help="one nominal corner locally")
    ap.add_argument("--pdk-root")
    ap.add_argument("--hosts", type=int)
    ap.add_argument("--output", type=Path, required=True)
    a = ap.parse_args()
    if a.output.exists():
        ap.error(f"record already exists: {a.output}")
    reference = json.loads(BASELINE.read_text())
    paths = {**bench.NETLISTS, "modulator_netlist_sha256": CHOP_MODULATOR}
    if any(reference[key] != sha256(bench.REPO / path) for key, path in bench.NETLISTS.items()):
        raise ValueError("baseline record and reference assembly do not match")
    body, req = inputs(a.stage, a.state == "straight")
    tag = f"held-q{a.stage}-{a.state}"
    try:
        rep, _, result = run_staged_case(HERE, a, tag, req, body, paths.values())
    except ValueError as exc:
        print(f"REFUSE: {exc}", file=sys.stderr)
        return 1
    if reference["pdk_sources_stamp"] != result["pdk_sources_stamp"]:
        raise ValueError("baseline and candidate PDK stamps differ")
    rows = bench.extract(rep)
    if problems := bench.corners_ok(rows):
        raise ValueError(f"unusable held spectra: {problems}")
    # A successful spectrum extraction does not grade the switched system.
    result.pop("pass")
    result.update(quantity="held phi2 noise across Ci, before aperture sampling",
                  state=a.state, stage=a.stage, shared_bias_uA=10,
                  corner_set="nominal only" if a.probe else "DR-002 45-corner grid",
                  baseline_sha256=sha256(BASELINE),
                  corners={cid: compare(row, reference["corners"][cid], a.stage)
                           for cid, row in rows.items()})
    with a.output.open("x") as f:
        json.dump(result, f, indent=2, allow_nan=False)
        f.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
