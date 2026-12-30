"""Select the first-stage #533 DUT in fixtures that also serve the reference cell."""
import hashlib
import json
import math
from pathlib import Path
import re
import shutil
import sys
import tempfile

import settling_common as sc

BASE_MODULATOR = "design/modulator/modulator.spice"
CHOP_MODULATOR = "design/modulator/modulator_chop.spice"
BASE_OTA = "design/ota/ota_fd.spice"
CHOP_OTA = "design/ota/ota_chop.spice"
GROUPS = {"pair": ("XM1", "XM2"), "sinks": ("XMN1", "XMN2"), "sources": ("XMP1", "XMP2")}


def chopped_modulator(body):
    """Change only the assembled DUT and its include, keeping existing probes."""
    if body.count(f'.include "../../{BASE_MODULATOR}"') != 1:
        raise ValueError("missing reference modulator include")
    body, count = re.subn(r"^(Xmod .* clk bs) modulator$", r"\1 modulator_chop", body, flags=re.M)
    if count != 1:
        raise ValueError("missing assembled modulator instance")
    return body.replace(BASE_MODULATOR, CHOP_MODULATOR)


def held_ota(body, state, *, transient=False):
    """Place each standalone OTA at the specified legal integrate-phase orientation."""
    if state not in ("straight", "crossed"):
        raise ValueError(f"unknown chopper state {state}")

    def replace(match):
        instance, pins = match.groups()
        rail = "vdda" if state == "straight" else "0"
        if transient:
            # Release the preset before the settling bench's reset opens.
            preset = (f"Vpre_{instance} pre_{instance} 0 PWL(0 1 0.5n 1 0.6n 0)\n"
                      f"Spre_{instance} {instance}.xch.sh {rail} pre_{instance} 0 pre_{instance}\n"
                      f".model pre_{instance} sw vt=0.5 vh=0.1 ron=1 roff=1e15")
        else:
            preset = f"Lstate_{instance} {instance}.xch.sh {rail} 1e12"
        return f"{instance} {pins} 0 vdda vdda 0 ota_chop\n{preset}"
    body, count = re.subn(r"^(Xota\w*) (.*) ota_fd$", replace, body, flags=re.M)
    if not count:
        raise ValueError("missing standalone OTA instance")
    return body.replace(BASE_OTA, CHOP_OTA)


def held_output(bench, args):
    if args.record_name != "record.json":
        return bench / args.record_name
    prefix = "probe" if args.probe else "record"
    return bench / f"{prefix}-i533-{args.chop_state}.json"


def add_polarity_checks(request, body, state):
    """Verify the selected conduction path after the fixture releases preset."""
    high, low = ("pos", "neg") if state == "straight" else ("neg", "pos")
    instances = re.findall(r"^(Xota\w*) .* ota_chop$", body, re.M)
    checks = []
    save = request["options"].get("save_vectors")
    for instance in instances:
        name = instance.lower()
        key = "chop_polarity" if len(instances) == 1 else "chop_polarity_" + name
        checks.append(key)
        request["measurements"].append({
            "name": key, "limits": {"min": 0.8},
            "expr": f"vecmin(v({name}.{high},{name}.{low})/v(vdda)*(time ge 1n)+2*(time lt 1n))",
        })
        if save is not None:
            save.extend([f"v({name}.pos)", f"v({name}.neg)"])
    return checks


def expected_points(request, probe):
    if probe:
        return [("tt", 1.8, 27)]
    if "units" in request["corners"]:
        return [sc.corner_key(c) for c in request["corners"]["units"]]
    return sc.grid_corner_keys()


def verify_measurements(rep, raw, request, probe):
    mc = request.get("monte_carlo")
    expected = set()
    for p, v, t in expected_points(request, probe):
        for i in (range(mc["n"]) if mc else [None]):
            suffix = f"/mc{i}" if i is not None else ""
            expected.add((f"{p}/{v:.3f}V/{t:g}C{suffix}", p, v, t, i))
    identities = [(c["corner_id"], *sc.corner_key(c), (c.get("monte_carlo") or {}).get("sample_index"))
                  for c in rep["corners"]]
    if (len(identities) != len(expected) or set(identities) != expected
            or set(raw) != {point[0] for point in expected}):
        raise ValueError("incomplete or duplicated PVT/sample set")
    if rep.get("status") not in ("pass", "fail") or any(
            c.get("status") not in ("pass", "fail") for c in rep["corners"]):
        raise ValueError("simulator returned an incomplete or erroneous run")
    if mc:
        reported = rep["environment"].get("monte_carlo") or {}
        if any(reported.get(k) != mc[k] for k in ("n", "seed", "vary", "seed_scope")):
            raise ValueError("Monte Carlo population or seed policy differs from the request")
    for cid, row in raw.items():
        missing = [m["name"] for m in request["measurements"]
                   if row.get(m["name"]) is None or not math.isfinite(row[m["name"]])]
        if missing:
            raise ValueError(f"{cid} missing {missing}; diagnostics {row['diagnostics']}")


def run_staged_case(bench, args, tag, request, body, paths, *, extra_files=(), read_artifacts=None):
    """Run one native fixture with ephemeral inputs, retaining its validated identity."""
    repo = bench.parents[1]
    pin = json.loads((repo / "sim/pdk.json").read_text())
    root, stamp = sc.require_pinned_stamp(pin, args.pdk_root)
    hashes = {p: sc.sha256(repo / p) for p in paths}
    with tempfile.TemporaryDirectory(dir=bench.parent, prefix=".chop-sim-") as directory:
        tmp = Path(directory)
        deck = tmp / request["netlist"]
        deck.write_text(body)
        for file in extra_files:
            shutil.copyfile(file, tmp / file.name)
        submitted = tmp / "request.json"
        submitted.write_text(json.dumps(request, indent=2) + "\n")
        nominal = sc.probe_request_text(submitted) if args.probe else None
        fields = [m["name"] for m in request["measurements"]]
        evidence = bench / ".artifacts"
        evidence.mkdir(exist_ok=True)
        artifacts = Path(tempfile.mkdtemp(prefix=f"{tag}-", dir=evidence))
        result = sc.run_klt(submitted, args.probe, tmp, tag, None, keys=fields, artifacts_dir=artifacts,
                            hosts=None if args.probe else getattr(args, "hosts", None),
                            probe_text=nominal, pdk_root=root if args.probe else None,
                            outdir=None if args.probe else bench / ".partials" / tag,
                            resume=getattr(args, "resume", False) and not args.probe)
        if result is None:
            raise ValueError("no usable KLT report")
        rep, raw = result
        identity = sc.report_identity_problems(rep, hashes, pin, deck_sha256=sc.sha256(deck))
        if identity or any(sc.sha256(repo / p) != digest for p, digest in hashes.items()):
            raise ValueError(f"circuit identity changed: {identity}")
        closure = rep["environment"]["netlist_closure"]
        for file in extra_files:
            if not any(Path(e["path"]).name == file.name and e["sha256"] == sc.sha256(file) for e in closure):
                raise ValueError(f"missing reference fixture in netlist closure: {file.name}")
        verify_measurements(rep, raw, request, args.probe)
        metadata = {"pdk_sources_stamp": stamp, "engine": rep["environment"]["engine_version"],
                    "provenance": rep["provenance"], "netlist_closure": closure, "model_netlists": hashes,
                    "deck_sha256": sc.sha256(deck), "grid_request_sha256": sc.sha256(submitted),
                    "executed_request_sha256": hashlib.sha256(nominal.encode()).hexdigest() if args.probe else sc.sha256(submitted),
                    "pass": rep["status"] == "pass"}
        if rep["environment"].get("remote"):
            metadata["remote"] = rep["environment"]["remote"]
        if read_artifacts is not None:
            metadata["corners"] = read_artifacts(rep)
    return rep, raw, metadata


def simulate_held(bench, args, *, instrument=None):
    """Use the original amplifier request with a single, verified switch orientation."""
    state = args.chop_state
    request = json.loads((bench / "request.json").read_text())
    transient = request["analysis"]["kind"] == "tran"
    body = held_ota((bench / request["netlist"]).read_text(), state, transient=transient)
    if instrument is not None:
        body = instrument(request, body)
    checks = add_polarity_checks(request, body, state) if transient else []
    rep, raw, rec = run_staged_case(bench, args, f"held-{state}", request, body, (CHOP_OTA,))
    if any(row[k] < 0.8 for row in raw.values() for k in checks):
        raise ValueError("requested switch orientation missing during the transient")
    rec.update(fixture=f"{bench.name} with the first-stage chopper in held phi2",
               corner_set="tt/1.800V/27C only" if args.probe else f"{len(raw)} requested corners",
               state=state, ibias_uA=5, ota_netlist_sha256=rec["model_netlists"][CHOP_OTA])
    return rep, raw, rec


def run_held_scalar(bench, args, baseline_name, measurement, derive=None):
    """Compare the settling or gain result to its unchopped reference."""
    out = held_output(bench, args)
    if sc.refuse_existing_output(args.record, out):
        return 2
    base_path = bench / baseline_name
    base = json.loads(base_path.read_text())
    if base.get("netlist_sha256", base.get("ota_netlist_sha256")) != sc.sha256(bench.parents[1] / BASE_OTA):
        raise ValueError("reference record and original OTA do not match")
    try:
        _, raw, rec = simulate_held(bench, args)
    except ValueError as exc:
        print(f"REFUSE: {exc}", file=sys.stderr)
        return 1
    rows = derive(raw) if derive else raw
    for cid, r in rows.items():
        r["baseline_" + measurement] = base["corners"][cid][measurement]
    rec.update(corners=rows, baseline_record_sha256=sc.sha256(base_path))
    print(json.dumps({cid: {measurement: r[measurement], "baseline": r["baseline_" + measurement],
                            "status": r["status"]} for cid, r in rows.items()}, indent=2))
    if args.record:
        with out.open("x") as f:
            json.dump(rec, f, indent=2, allow_nan=False)
            f.write("\n")
    return 0 if rec["pass"] else 1
