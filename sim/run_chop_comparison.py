#!/usr/bin/env python3
"""Run matched comparator-decision and integrator-ci requests for the #533 assembly."""
import argparse
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import settling_common as sc
from chop_fixture import BASE_MODULATOR, BASE_OTA, CHOP_MODULATOR, chopped_modulator, run_staged_case

BASE_INT = "design/integrator/integrator.spice"
CHOP_INT = "design/integrator/integrator_chop.spice"
COMP = "design/modulator/comparator/comparator.spice"
CASE = {"comparator-decision": ("loop", "trip"),
        "integrator-ci": ("pre_v0", "post_v0", "post_v0p1", "post_v0p2", "post_dac",
                          "i106_post_v0p2", "i106_post_v0p6")}


def configure(bench, variant, body, candidate):
    if bench == "comparator-decision":
        if body.count("Ibias vdda ibias 5u\n") != 1:
            raise ValueError("unrecognized shared bias in comparator fixture")
        body = body.replace("Ibias vdda ibias 5u\n", "Ibias vdda ibias 10u\n")
        if candidate:
            body = chopped_modulator(body)
        return body, (CHOP_MODULATOR if candidate else BASE_MODULATOR, BASE_OTA, COMP)
    if variant == "pre_v0":
        return body, (BASE_OTA,)
    if not candidate:
        return body, (BASE_INT, BASE_OTA)
    if f'.include "../../{BASE_INT}"' not in body or " voutp voutn integrator\n" not in body:
        raise ValueError("unrecognized first-stage DUT in charge-injection fixture")
    body = body.replace(BASE_INT, CHOP_INT).replace(f'.include "../../{BASE_OTA}"\n', '')
    return body.replace(" voutp voutn integrator\n", " voutp voutn integrator_chop\n"), (CHOP_INT,)


def simulate(args, variant_dir, request, name):
    source = variant_dir / request["netlist"]
    body, paths = configure(args.bench, args.variant, source.read_text(), name == "candidate")
    tag = f"i533-{args.variant}-{name}" + ("-mc" if args.mc else "")
    archived = (variant_dir / "integrator_pre_i92.spice",) if args.variant == "pre_v0" else ()
    rep, raw, rec = run_staged_case(variant_dir, args, tag, request, body, paths, extra_files=archived)
    rec["native_status"] = rep["status"]
    rec["corners"] = raw
    if args.mc:
        # Keep the same offset regression and sampling uncertainty as the
        # original pre/post mismatch comparison.
        sys.path.insert(0, str(variant_dir))
        from run_ci import mc_stats, trim_mc_samples
        rec["monte_carlo_environment"] = rep["environment"]["monte_carlo"]
        rec["per_base_point"] = mc_stats(raw)
        rec["corners"] = trim_mc_samples(raw)
    return rec


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("bench", choices=CASE)
    ap.add_argument("variant")
    ap.add_argument("--probe", action="store_true", help="one local nominal corner (default is the batch grid)")
    ap.add_argument("--mc", action="store_true", help="the original integrator-ci mismatch request")
    ap.add_argument("--hosts", type=int)
    ap.add_argument("--resume", action="store_true")
    ap.add_argument("--pdk-root")
    ap.add_argument("--output", type=Path, required=True)
    a = ap.parse_args()
    if a.variant not in CASE[a.bench]:
        ap.error("choose a variant from " + ", ".join(CASE[a.bench]))
    if a.mc and (a.probe or a.bench != "integrator-ci" or a.variant not in ("pre_v0", "post_v0")):
        ap.error("--mc selects the fleet pre_v0 or post_v0 integrator-ci request")
    if a.resume and a.probe:
        ap.error("--resume selects a batch run")
    if a.output.exists():
        ap.error(f"record already exists: {a.output}")
    folder = HERE / a.bench
    parent = folder / ("request_" + ("mc_" if a.mc else "") + a.variant + ".json")
    request = json.loads(parent.read_text())
    names = ("archived_control",) if a.variant == "pre_v0" else ("reference", "candidate")
    rec = {"bench": a.bench, "variant": a.variant, "probe": a.probe, "monte_carlo": request.get("monte_carlo"),
           "bias_uA": 10 if a.bench == "comparator-decision" else 5, "reference_request_sha256": sc.sha256(parent)}
    try:
        for name in names:
            rec[name] = simulate(a, folder, request, name)
    except ValueError as exc:
        print(f"REFUSE: {exc}", file=sys.stderr)
        return 1
    with a.output.open("x") as f:
        json.dump(rec, f, indent=2, allow_nan=False)
        f.write("\n")
    return 0 if all(rec[n]["native_status"] == "pass" for n in names) else 1


if __name__ == "__main__":
    sys.exit(main())
