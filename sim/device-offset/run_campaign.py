"""Run the prepared requests on the fleet and reduce complete populations."""
import argparse
from datetime import datetime, timezone
import fcntl
import gzip
import json
import math
import os
from pathlib import Path
from statistics import mean, stdev
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import prepare as bench

FS_V = 1.2  # VREFP - VREFN, the differential voltage for y = 1.
TT = bench.ANCHOR_POINTS[0]


def anchor_name(point):
    process, supply, temp = point
    return f"{process}_mm/{supply:.3f}V/{temp}C"


def offset_interval(corner, dut):
    """Physical additive offset is minus the input null for either device."""
    measurements = {m["name"]: m for m in corner["measurements"]}
    edges = ("neg_edge", "pos_edge") if dut == "comparator" else ("null_v", "null_v")
    brackets = []
    for name in edges:
        m = measurements[name]
        search = m.get("search", {})
        if m["status"] != "pass" or not search.get("converged"):
            raise ValueError("unconverged " + name)
        lo, hi = search["lo"], search["hi"]
        if not 0 < hi - lo <= bench.SEARCH_TOL_V * (1 + 1e-8):
            raise ValueError("invalid search interval for " + name)
        brackets.append((lo, hi))
    lower, upper = brackets[0][0], brackets[1][1]
    if upper <= lower:
        raise ValueError("inverted decision thresholds")
    return -(upper + lower) / 2, (upper - lower) / 2


def distributions(dut, request, corners):
    n = request["monte_carlo"]["n"]
    populations = {anchor_name((u["process"].removesuffix("_mm"), u["supply_v"]["vdda"],
                                u["temperature_c"])): {} for u in request["corners"]["units"]}
    for c in corners:
        anchor, _, sample = c["corner_id"].rpartition("/mc")
        idx = int(sample)
        rows = populations[anchor]
        if idx in rows or not 0 <= idx < n:
            raise ValueError(f"unexpected sample {c['corner_id']}")
        rows[idx] = c

    results, errors = {}, []
    for anchor, rows in populations.items():
        offsets, half_widths, failed, unbracketed = [], [], [], []
        seen_seeds = set()
        for i in range(n):
            c = rows.get(i)
            if c is None or c["status"] != "pass":
                diagnostics = c.get("diagnostics", []) if c else []
                bracket_error = any("[search_bracket_invalid]" in d.get("message", "")
                                    for d in diagnostics)
                (unbracketed if bracket_error else failed).append(i)
                continue
            sample = c["monte_carlo"]
            point = (c["process"].removesuffix("_mm"), c["supply_v"]["vdda"], c["temperature_c"])
            if (anchor_name(point) != anchor or sample["sample_index"] != i or
                    sample["seed_scope"] != "point" or sample["mismatch_seed"] in seen_seeds):
                raise ValueError(f"{c['corner_id']}: sample identity mismatch")
            seen_seeds.add(sample["mismatch_seed"])
            try:
                offset, half_width = offset_interval(c, dut)
            except (ValueError, KeyError, TypeError):
                failed.append(i)
                continue
            offsets.append(offset)
            half_widths.append(half_width)
        if failed or unbracketed:
            # No complete-population point estimate exists for this attempt.
            # The raw report keeps every returned corner and diagnostic.
            errors.append(f"{dut} {anchor}: requested {n}, failed {len(failed)} {failed}, "
                          f"unbracketed {len(unbracketed)} {unbracketed}")
            continue
        sigma = stdev(offsets)
        results[anchor] = {
            "n": n, "failed": 0, "unbracketed": 0, "seed": request["monte_carlo"]["seed"],
            "mean_V": mean(offsets), "mean_se_V": sigma / math.sqrt(n), "sigma_V": sigma,
            "sigma_se_V": sigma / math.sqrt(2 * (n - 1)),
            "max_offset_half_bracket_V": max(half_widths), "offset_V_by_sample_index": offsets,
        }
    if errors:
        raise ValueError("\n".join(errors))
    return results


def fleet_receipts(env, inputs):
    if env["backend"]["resolved"] != "batch" or env["engine_host"] != "worker":
        raise ValueError("the record requires a batch worker report")
    if env["models_lib_sha256"] != inputs["models_lib_sha256"]:
        raise ValueError("submitter model library changed")
    remote = env["remote"]
    receipts = []
    for job in remote.get("fleet", [remote]):
        if not job or job.get("provider") != "aws-batch-fleet" or not job.get("job_id"):
            raise ValueError("missing batch job identity")
        worker = job["worker_environment"]
        if (worker["pdk_stamp_comparison"]["status"] != "match" or
                worker["pdk"]["stamp_sha256"] != inputs["pdk_stamp_sha256"] or
                job.get("runner_models_lib_sha256") != inputs["models_lib_sha256"]):
            raise ValueError(f"worker PDK or model library mismatch on {job['job_id']}")
        receipts.append({"job_id": job["job_id"], "runner_klt": job["runner_klt_version"],
                         "worker_pdk_stamp_sha256": worker["pdk"]["stamp_sha256"],
                         "models_lib_sha256": job["runner_models_lib_sha256"]})
    if not receipts:
        raise ValueError("empty fleet report")
    return receipts


def reduce_run(dut, mode, report, request, inputs, deck_sha):
    env = report["environment"]
    if env["netlist_sha256"] != deck_sha:
        raise ValueError("reported deck differs from prepared input")
    mc = env["monte_carlo"]
    expected = request["monte_carlo"]
    for key in ("seed", "n", "vary", "seed_scope", "mismatch_scale"):
        if mc.get(key) != expected.get(key):
            raise ValueError(f"{dut}-{mode}: Monte Carlo {key} differs from request")
    if mode not in bench.GROUPS[dut] and mc.get("instance_mismatch"):
        raise ValueError(f"{dut}-{mode}: unexpected instance selection")
    if mode in bench.GROUPS[dut]:
        gate = mc["instance_mismatch"]["instances"]
        active = {row["instance"].lower() for row in gate if row["randomised"]}
        if active != set(bench.GROUPS[dut][mode].lower().split()):
            raise ValueError("randomised devices differ from requested attribution group")
    coverage = {f["family"]: f["active"] for f in mc["family_mismatch"]}
    families = ("mosfet", "resistor", "capacitor") if dut == "ota" else ("mosfet", "resistor")
    if mode != "off" and coverage.get("mosfet") is not True:
        raise ValueError("MOS mismatch coverage unconfirmed")
    rows = distributions(dut, request, report["corners"])
    if report["status"] != "pass":
        raise ValueError(f"{dut}-{mode}: klt report status is {report['status']}")
    if mode == "off" and any(row["sigma_V"] != 0 for row in rows.values()):
        raise ValueError(f"{dut}: mismatch-off samples vary")
    if mode in ("all", "pilot") and any(row["sigma_V"] == 0 for row in rows.values()):
        raise ValueError(f"{dut}: all-device mismatch produced a flat population")
    return {
        "populations": rows, "batch": fleet_receipts(env, inputs),
        "klt": report["provenance"]["klt_version"], "engine": env["engine_version"],
        "family_mismatch": mc["family_mismatch"],
        "not_covered": [f for f in families if mode == "off" or coverage.get(f) is not True],
    }


def run(directory, inputs, dut, mode, points=None):
    request = bench.make_request(dut, mode, inputs["pdk_stamp_sha256"], points)
    name = f"{dut}-{mode}"
    path = directory / f"{name}.json"
    if mode in ("all", "off") and not path.exists():
        bench.write_json(path, request)
    if json.loads(path.read_text()) != request:
        raise ValueError(f"{path} differs from the expected request")
    deck_sha = bench.sha256(directory / request["netlist"])
    digests = {"request_sha256": bench.sha256(path), "deck_sha256": deck_sha}
    if mode not in ("all", "off") and inputs["requests"][name] != digests:
        raise ValueError(f"{name}: prepared inputs have changed")
    # Isolate klt checkpoints by request and deck, including for the
    # production anchors selected from each device's pilot.
    work = directory / f"{name}-{digests['request_sha256'][:12]}-{deck_sha[:12]}"
    work.mkdir(exist_ok=True)
    raw = work / "report.json.gz"
    report_path = raw
    if not raw.exists():
        attempt = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        report_path = work / f"attempt-{attempt}.json.gz"
        cmd = ["klt", "sim", str(path), "--backend", "batch", "--resume", "-o", str(work),
               "--format", "text", "--report-out", str(report_path)]
        print(f"Submitting {name}", flush=True)
        with (work / "submit.log").open("a") as log:
            result = subprocess.run(cmd, stdout=log, stderr=log)
        if result.returncode:
            if report_path.is_file():
                with gzip.open(report_path, "rt") as f:
                    attempt_report = json.load(f)
                if "corners" in attempt_report:
                    try:
                        distributions(dut, request, attempt_report["corners"])
                    except ValueError as exc:
                        raise ValueError(f"{report_path}: {exc}") from exc
            raise RuntimeError(f"klt sim {name} exited {result.returncode}. See {work}/submit.log")
    with gzip.open(report_path, "rt") as f:
        report = json.load(f)
    record = reduce_run(dut, mode, report, request, inputs, deck_sha)
    if report_path != raw:
        report_path.rename(raw)
    record.update(digests, report_sha256=bench.sha256(raw))
    return record


def model_mapping(dut, populations):
    # Both sampling capacitors connect to the displaced summing node in phi2,
    # one on the signal and one on the DAC path. Using nominal model-B ratios.
    gain = 1 if dut == "comparator" else 0.5 + 0.5
    return {anchor: {field.removesuffix("_V") + "_FS": row[field] * gain / FS_V
                     for field in ("mean_V", "mean_se_V", "sigma_V", "sigma_se_V")}
            for anchor, row in populations.items()}


def ota_crosscheck(full):
    path = bench.HERE.parent / "integrator-ci/record-mc.json"
    old = json.loads(path.read_text())
    return {
        "source": str(path.relative_to(bench.ROOT)), "source_sha256": bench.sha256(path),
        "integrator_netlist_sha256": old["integrator_netlist_sha256"],
        "ota_netlist_sha256": old["ota_netlist_sha256"],
        "method": "Historical unity-feedback reset voltage on the earlier integrator cell.",
        "by_anchor": {
            anchor: {"earlier_n": old["derived"]["post_i92"][anchor]["n"],
                     "earlier_sigma_V": old["derived"]["post_i92"][anchor]["sigma_ota_offset_meas_V"],
                     "standalone_sigma_V": values["sigma_V"]}
            for anchor, values in full["populations"].items()
        },
    }


def campaign(directory):
    inputs = json.loads((directory / "inputs.json").read_text())
    for path, digest in inputs["source_sha256"].items():
        if bench.sha256(bench.ROOT / path) != digest:
            raise ValueError(f"source changed since preparation: {path}")
    record = {
        "result_kind": "simulated, schematic transistor-level", "sources": inputs["source_sha256"],
        "pdk_sources": inputs["pdk_sources"], "pdk_stamp_sha256": inputs["pdk_stamp_sha256"],
        "models_lib_sha256": inputs["models_lib_sha256"], "seed_scope": "point",
        "statistics": "Additive offset is minus the input null. Sigma uses n-1. "
                      "SE(mean) = s/sqrt(n), SE(sigma) approximately s/sqrt(2(n-1)) "
                      "under independent normal draws. Resolution is the largest half-bracket.",
        "anchor_selection": "For each DUT, rank non-TT DR-002 anchors by descending pilot "
                            "sample standard deviation in volts. Take the first two, retaining "
                            "DR-002 order for ties. Use an independent base seed for production.",
        "attribution_method": "At TT, enable mismatch for one disjoint device group per run. "
                              "Rank by sample variance. Group variances can interact.",
        "model_b": {
            "differential_V_per_FS": FS_V,
            "comparator_offset": {"derivation": "y=sign(x2+off), x2=Vid/1.2. off=-Vtrip/1.2."},
            "ci_offset": {"derivation": "OTA inp=sumn and inn=sump. The differential summing "
                          "node in phi2 is -Vnull. Both top plates start at VCM in phi1, so "
                          "the ideal offset step is -(Csi+Csr)/Ci * Vnull. Model B assigns "
                          "0.5 to each ratio. Divide that differential step by 1.2 V/FS.",
                          "units": "FS per clock on integrator 1"},
            "unrepresented": ["independent integrator-2 OTA offset", "common-mode offsets"],
        },
        "test_conditions": {
            "input_common_mode_V": 0.9, "per_ota_bias_A": 5e-6,
            "comparator_output_load_F_per_side": 5e-15, "comparator_read_time_s": 90e-9,
            "initial_input_range_V": [-0.08, 0.08], "search_tolerance_V": bench.SEARCH_TOL_V,
        },
        "devices": {},
    }
    for dut in bench.DUT:
        deck = directory / f"{dut}.cir"
        if deck.read_text() != bench.circuit(dut):
            raise ValueError(f"{deck} does not reproduce the current DUT and bench")
        pilot = run(directory, inputs, dut, "pilot")
        worst = sorted(bench.ANCHOR_POINTS[1:],
                       key=lambda p: -pilot["populations"][anchor_name(p)]["sigma_V"])[:2]
        selected = [TT, *worst]
        full = run(directory, inputs, dut, "all", selected)
        control = run(directory, inputs, dut, "off", selected)
        groups = []
        for group, devices in bench.GROUPS[dut].items():
            grouped = run(directory, inputs, dut, group)
            groups.append({"group": group, "devices": devices.split(), **grouped})
        groups.sort(key=lambda g: -g["populations"][anchor_name(TT)]["sigma_V"])
        record["devices"][dut] = {
            "pilot": pilot, "selected": [anchor_name(p) for p in selected],
            "mismatch_on": full, "mismatch_off": control, "attribution_at_tt": groups,
        }
        if dut == "ota":
            record["devices"][dut]["crosscheck"] = ota_crosscheck(full)
        param = "comparator_offset" if dut == "comparator" else "ci_offset"
        record["model_b"][param]["by_anchor"] = model_mapping(dut, full["populations"])
    return record


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("directory", type=Path, help="directory created by prepare.py")
    ap.add_argument("record", type=Path, help="new append-only record")
    args = ap.parse_args()
    if args.record.exists():
        ap.error(f"record already exists: {args.record}")
    with (args.directory / ".campaign.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        result = campaign(args.directory.resolve())
    args.record.parent.mkdir(parents=True, exist_ok=True)
    data = json.dumps(result, indent=2, allow_nan=False) + "\n"
    with tempfile.NamedTemporaryFile(mode="w", dir=args.record.parent) as f:
        f.write(data)
        f.flush()
        # Publish only complete JSON. A concurrent writer cannot replace it.
        os.link(f.name, args.record)


if __name__ == "__main__":
    main()
