#!/usr/bin/env python3
"""Integrator settling runner (simulated, transistor-level). See README.md.

Default: submit request_int1.json and request_int2.json (45-point DR-002 grid
each) through `klt sim`, which sends them to the batch fleet; never falls back
to a local grid.
--variant: run one variant only. Each completed variant is saved under
.partials/, so a fleet capacity refusal on one variant does not discard the
other's 45 corners: re-run the missing variant later and --record assembles
record.json from both.
--probe: one tt/27C/1.8V corner of one variant, run locally (bench debugging,
no record), or --probe both to record both loads at that one corner.
"""
import argparse, json, math, pathlib, shutil, sys, tempfile

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
from make_request import CHOP_NETLIST, CHOP_PHASES, ERR_MAX, write_inputs
import settling_common as sc
from settling_common import (klt_version, measurements_present,
                             require_pinned_stamp, run_klt, sha256, summarize)

VARIANTS = ("int1", "int2")
PARTIALS = HERE / ".partials"      # per-variant results, gitignored (see README)
ARTIFACTS = HERE / ".artifacts"    # raw klt report / batch receipt, gitignored
NETLISTS = {
    "integrator_netlist_sha256": "design/integrator/integrator.spice",
    "ota_netlist_sha256": "design/ota/ota_fd.spice",
}


def netlists(v):
    return {"integrator_netlist_sha256": CHOP_NETLIST} if v in CHOP_PHASES else NETLISTS


def shas(v, directory=None):
    directory = directory or HERE
    return {**sc.shas(directory / f"request_{v}.json", directory / f"integrator_settling_{v}.cir"),
            **{k: sha256(REPO / path) for k, path in netlists(v).items()}}


def report_fields(rep):
    """Retain the execution identity and raw corner coordinates in each partial."""
    env = rep.get("environment") or {}
    try:
        identities = [[c["corner_id"], *sc.corner_key(c)] for c in rep["corners"]]
    except (KeyError, TypeError):
        identities = []
    return {
        "provenance": rep.get("provenance"),
        "netlist_sha256": env.get("netlist_sha256"),
        "netlist_closure": env.get("netlist_closure"),
        "corner_identities": identities,
        **({"submit_override": env["submit_override"]} if "submit_override" in env else {}),
    }


def expected_corners(probe):
    points = [("tt", 1.8, 27)] if probe else sc.grid_corner_keys()
    return {f"{p}/{v:.3f}V/{t:g}C": [p, v, t] for p, v, t in points}


def validate_result(v, result, submitted, pin, probe):
    """Admit a completed stage only with the requested corners and identity."""
    rep = {"environment": {k: result.get(k) for k in ("netlist_sha256", "netlist_closure", "remote")},
           "provenance": result.get("provenance")}
    bad = sc.report_identity_problems(rep, {path: submitted[k] for k, path in netlists(v).items()},
                                      pin, deck_sha256=submitted["deck_sha256"])
    if bad:
        print(f"REFUSE: {v} report identity: {'; '.join(bad)}", file=sys.stderr)
        return False
    expected = expected_corners(probe)
    identities = result.get("corner_identities") or []
    try:
        reported = {cid: coords for cid, *coords in identities}
    except (ValueError, TypeError):
        reported = {}
    corners = result["corners"]
    if reported != expected or len(identities) != len(expected) or corners.keys() != expected.keys():
        print(f"REFUSE: {v} did not return each of the {len(expected)} requested corners once",
              file=sys.stderr)
        return False
    if v in CHOP_PHASES:
        if not measurements_present([corners], key="chop_polarity"):
            return False
        bad = {cid: c["chop_polarity"] for cid, c in corners.items()
               if not math.isfinite(c["chop_polarity"]) or c["chop_polarity"] < 0.8}
        if bad:
            print(f"REFUSE: {v} requested switch orientation missing in phi2: {bad}", file=sys.stderr)
            return False
    return measurements_present([corners])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pdk-root")
    ap.add_argument("--hosts", type=int, help="shard a fleet submission across N hosts")
    ap.add_argument("--chopped-int1", action="store_true",
                    help="exercise both switch polarities of integrator_chop at the 0.1 pF stage-one load")
    choices = (*VARIANTS, *CHOP_PHASES)
    ap.add_argument("--ibias-ua", type=float, default=5,
                    help="nominal current into the single OTA in each fixture, in microamps (default 5)")
    ap.add_argument("--variant", choices=choices, action="append",
                    help="run only this variant (repeatable); default: both")
    ap.add_argument("--probe", choices=(*choices, "both"),
                    help="one tt/27C/1.8V corner locally; both stages can write a nominal-only record")
    ap.add_argument("--record", action="store_true",
                    help="write record.json (refuses to overwrite: records are append-only)")
    ap.add_argument("--record-name", default="record.json",
                    help="record file name, for a re-run after a sizing change (new file)")
    ap.add_argument("--record-stage", choices=choices,
                    help="with --record: write one stage's completed 45-corner grid from .partials/ "
                         "(no simulation) when the other stage has no result; the record names the "
                         "missing stage and is never a pass")
    a = ap.parse_args()
    variants = CHOP_PHASES if a.chopped_int1 else VARIANTS
    requested = [*(a.variant or []), a.record_stage, a.probe]
    if any(v and v != "both" and v not in variants for v in requested):
        ap.error("select variants from " + ", ".join(variants))
    if a.record_stage and (not a.record or a.variant or a.probe):
        ap.error("--record-stage needs --record and excludes --variant and --probe")
    if not math.isfinite(a.ibias_ua) or a.ibias_ua <= 0:
        ap.error("--ibias-ua must be finite and positive")
    pin = json.load(open(REPO / "sim/pdk.json"))
    root, stamp = require_pinned_stamp(pin, a.pdk_root)
    out = HERE / a.record_name
    if sc.refuse_existing_output(a.record, out):
        return 2
    tmp = pathlib.Path(tempfile.mkdtemp(dir=HERE.parent, prefix=".integrator-settling-"))
    try:
        # A sibling of the bench preserves the decks' relative design includes.
        # Independent runs never overwrite one another's operating point.
        if a.chopped_int1:
            write_inputs(tmp, a.ibias_ua, chopped_int1=True)
        elif a.ibias_ua == 5:
            for v in variants:
                for name in (f"request_{v}.json", f"integrator_settling_{v}.cir"):
                    shutil.copyfile(HERE / name, tmp / name)
        else:
            write_inputs(tmp, a.ibias_ua)
        tag_suffix = "" if a.ibias_ua == 5 else f"-{a.ibias_ua}uA"

        def tag(v):
            return v + tag_suffix

        submitted = {v: {**shas(v, tmp), "pdk_sources_stamp": stamp} for v in variants}

        def valid(v, result):
            if shas(v, tmp) != {k: value for k, value in submitted[v].items()
                                if k != "pdk_sources_stamp"}:
                print(f"REFUSE: {v} circuit, request or deck changed during the run", file=sys.stderr)
                return False
            return validate_result(v, result, submitted[v], pin, bool(a.probe))

        inputs = dict(run_klt_fn=run_klt, request_fn=lambda v: tmp / f"request_{v}.json",
                      probe_request_fn=lambda v: tmp / f"probe_request_{v}.json", tag_fn=tag,
                      shas_fn=lambda v: submitted[v], summarize_fn=lambda v, c: summarize(c),
                      report_fields=report_fields, status_line=True)
        extra = {"keys": (*sc.KEYS, "chop_polarity")} if a.chopped_int1 else {}
        stages = (a.record_stage,) if a.record_stage else variants
        if a.probe:
            results = {}
            for v in variants if a.probe == "both" else (a.probe,):
                result = sc.run_probe(v, tmp, pdk_root=root, **extra, **inputs)
                if result is None or not valid(v, result):
                    return 1
                result["grid_request_sha256"] = result.pop("request_sha256")
                results[v] = result
            if a.probe != "both":
                print(json.dumps(results[a.probe]["corners"], indent=2))
                return 0
        else:
            if a.hosts:
                extra["hosts"] = a.hosts
            run = tuple(dict.fromkeys(a.variant)) if a.variant else variants
            if a.record_stage:
                run = ()
            results = sc.run_variant_set(
                stages, run, tmp, artifacts_dir=ARTIFACTS,
                partial_fn=lambda v: PARTIALS / f"{tag(v)}.json",
                reuse_label_fn=lambda v: f".partials/{tag(v)}.json",
                validate_fn=valid, submit_kwargs_fn=lambda v: extra, **inputs)
        if sc.refuse_missing_variants(stages, results):
            return 1
        # All variants must still describe the same circuit when assembled.
        if not all(valid(v, results[v]) for v in stages):
            return 1
        if not a.record:
            print("all variants complete; re-run with --record to write the record")
            return 0
        for result in results.values():
            result["summary"]["err_phase_misses"] = sorted(
                cid for cid, point in result["corners"].items() if point["err_phase"] > ERR_MAX)
        rec = {
            "fixture": "Integrator settling bench (issue #53): full integrator cell + ota_fd, integrate phase, 0.45 V per-side output step",
            "result_kind": "simulated (ngspice, transistor-level netlists of design/integrator + design/ota/ota_fd; not the behavioural model)",
            "conditions": {"ibias_uA": a.ibias_ua, "vcm_V": 0.9, "vrefp_V": 1.5, "vrefn_V": 0.3, "vin_diff_V": 0.6, "dn": 1,
                           "phase_ns": 97.66, "sample_after_phi2_midedge_ns": 97.66,
                           "reset": "bench-only ideal 1 ohm switches across Ci until 31 ns (cell has none)",
                           "clocks": "behavioural rail-to-rail on Vdda, 200 ps edges, no non-overlap generator",
                           "loads_per_side": {"int1": "0.1 pF (stage phasing case B)", "int2": "1.1 pF (case A bound)"},
                           "corner_set": ("nominal probe only, tt/1.800V/27C" if a.probe else
                                          "DR-002 full grid, 5 process x 3 T x 3 Vdda")},
            "pass_criterion": "err_phase <= 1e-4 (residual error at 97.66 ns after the phi2 edge, relative to the "
                              "settled differential step) at every corner, plus the two reference-validity gates",
            "pdk_sources_stamp": stamp,
            "pdk_pin": {"file": "sim/pdk.json", "open_pdks_revision": pin["open_pdks_revision"]},
            "klt": klt_version(results[stages[0]].get("provenance")),
            **{k: results[stages[0]][k] for k in netlists(stages[0])},
            "variants": results,
            "pass": not a.record_stage and all(r["pass"] for r in results.values()),
        }
        if a.chopped_int1:
            rec["fixture"] = "First-stage integrator_chop settling (issue #533), both switch orientations"
            rec["result_kind"] = "simulated (ngspice, transistor-level integrator_chop including OTA and divider)"
            rec["conditions"]["loads_per_side"] = {v: "0.1 pF" for v in stages}
            rec["conditions"]["polarity_gate"] = "commanded TG control differential >= 0.8 V/V throughout phi2"
        if a.record_stage:
            rec["missing_stages"] = [v for v in variants if v not in stages]
        with out.open("x") as f:
            f.write(json.dumps(rec, indent=2) + "\n")
        print(f"wrote {out.name}: pass={rec['pass']}")
        return 0 if rec["pass"] else 1
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
