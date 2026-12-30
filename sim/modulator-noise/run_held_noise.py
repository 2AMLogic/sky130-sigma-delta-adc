#!/usr/bin/env python3
"""Compare one held chopper orientation to the #539 assembled noise record.

Run with --probe for TT or submit the original DR-002 grid on the batch fleet.
These are static phi2 spectra across Ci. No sampled-noise grade is assigned.
"""
import argparse
import json
import math
import re
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import run_noise as bench
from make_request import BW_HZ, F0_HZ, F_HI, IBIAS_NEW_A, NYQ_HZ, TOP_FLICKER, TOP_THERMAL, deck_text, nz, variant_request
from chop_fixture import GROUPS, CHOP_MODULATOR, chopped_modulator, run_staged_case
from settling_common import sha256

BASELINE = HERE / "record-i539-ib10u.json"

BANDS = ("fl_grade", "fl_fold", "th_bb", "th_fold", "nz_tot")


def inputs(stage, state, image):
    v = f"q{stage}"
    body = deck_text(v, IBIAS_NEW_A)
    # Force the legal stored bit at DC. As for the four existing Lf in the
    # fixture, this inductor is open to small signal throughout the sweep.
    # The latch, drivers, switch resistances and their noise remain in circuit.
    if state != "reference":
        body = chopped_modulator(body)
        rail = "vdda" if state == "straight" else "0"
        body += f"Lstate xmod.xi1.xota.xch.sh {rail} 1e12\n"
    req = variant_request(v, IBIAS_NEW_A)
    if image is not None:
        # Resolve this image directly. The broadband logarithmic grid has no
        # guarantee of even one point inside a 40 kHz window at MHz and above.
        centre = image * NYQ_HZ
        lo, hi = centre - BW_HZ, centre + BW_HZ
        req["analysis"]["args"] = f"v(nqci{stage}) Vinp lin 81 {lo:.12g} {hi:.12g} 1"
        halves = {"lower": (lo, centre - F0_HZ), "upper": (centre + F0_HZ, hi)}
        req["measurements"] = [nz(f"{mech}_{side}", *band, mech, limit)
                               for mech, limit in (("flicker", TOP_FLICKER), ("thermal", TOP_THERMAL))
                               for side, band in halves.items()]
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


def image_powers(row):
    result = {}
    for mech in ("flicker", "thermal"):
        sides = [row["m"][f"{mech}_{side}"] for side in ("lower", "upper")]
        by_group, by_device = {}, {}
        for measurement in sides:
            summary = bench.leaf_summary(measurement)
            if summary is None:
                raise ValueError("missing image contributors")
            for name, power in summary["by_group_V2"].items():
                by_group[name] = by_group.get(name, 0.0) + power
            for leaf in measurement["noise"]["contributors"]:
                device = re.search(r"\.xmod\.xi1\.xota\.(\w+)\.", leaf["name"])
                if device:
                    name = device[1].upper()
                    by_device[name] = by_device.get(name, 0.0) + leaf["value"]**2
        lower, upper = [m["value"]**2 for m in sides]
        result[mech] = {"lower_Ci_V2": lower, "upper_Ci_V2": upper,
                        "sum_Ci_V2": lower + upper, "listed_by_group_Ci_V2": by_group,
                        "listed_stage1_device_pairs_Ci_V2": {
                            g: sum(by_device.get(name, 0.0) for name in devices)
                            for g, devices in GROUPS.items()},
                        "unlisted_Ci_V2": max(0.0, lower + upper - sum(by_group.values()))}
    return result


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--stage", type=int, choices=(1, 2), default=1)
    ap.add_argument("--state", choices=("reference", "straight", "crossed"), required=True)
    ap.add_argument("--image", type=int, help="resolve the two DR-009 sidebands around this multiple of fs/2")
    ap.add_argument("--probe", action="store_true", help="one nominal corner locally")
    ap.add_argument("--pdk-root")
    ap.add_argument("--hosts", type=int)
    ap.add_argument("--output", type=Path, required=True)
    a = ap.parse_args()
    if a.image is not None and not 1 <= a.image <= (F_HI - BW_HZ) / NYQ_HZ:
        ap.error("--image must select a complete positive-frequency image within the 100 GHz band")
    if a.output.exists():
        ap.error(f"record already exists: {a.output}")
    reference = json.loads(BASELINE.read_text())
    paths = dict(bench.NETLISTS)
    if a.state != "reference":
        paths["modulator_netlist_sha256"] = CHOP_MODULATOR
    if any(reference[key] != sha256(bench.REPO / path) for key, path in bench.NETLISTS.items()):
        raise ValueError("baseline record and reference assembly do not match")
    body, req = inputs(a.stage, a.state, a.image)
    tag = f"held-q{a.stage}-{a.state}"
    if a.image is not None:
        tag += f"-image{a.image}"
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
                  baseline_sha256=sha256(BASELINE))
    if a.image is None:
        result["corners"] = {cid: compare(row, reference["corners"][cid], a.stage)
                             for cid, row in rows.items()}
    else:
        centre = NYQ_HZ * a.image
        result.update(image_centre_Hz=centre,
                      sidebands_Hz=[[centre - BW_HZ, centre - F0_HZ], [centre + F0_HZ, centre + BW_HZ]],
                      corners={cid: image_powers(row) for cid, row in rows.items()})
    with a.output.open("x") as f:
        json.dump(result, f, indent=2, allow_nan=False)
        f.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
