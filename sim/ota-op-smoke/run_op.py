#!/usr/bin/env python3
"""OTA operating-point smoke runner (smoke check, not a performance claim). See README.md."""
import argparse, hashlib, json, pathlib, re, subprocess, sys, tempfile

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(HERE.parent))
from chop_fixture import BASE_OTA, CHOP_OTA, held_ota
from settling_common import ngspice_version, require_pinned_pdk, sha256

VCM = 0.9
CM_TOL = 0.050    # output common mode within 50 mV of VCM
SYM_TOL = 0.001   # outp - outn within 1 mV at zero differential input
# total VDDA current incl. the 5 uA ibias, sanity band. Raised from (50, 150) uA in
# issue #51: tail and output-branch currents were doubled so the step settles in
# the 97.66 ns phase (SIZING.md). 250 uA is ~0.45 mW per OTA, under half of spec row 13.
IVDD_BAND = (100e-6, 250e-6)
NODES = ("outp", "outn", "xota.cr", "xota.vcn", "xota.vcp", "xota.tail",
         "xota.fa", "xota.fb", "xota.sa", "xota.sb")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pdk-root")
    ap.add_argument("--record", action="store_true", help="overwrite record.json")
    ap.add_argument("--chop-state", choices=("straight", "crossed"), help="exercise the #533 first-stage OTA in phi2")
    ap.add_argument("--record-name", help="append a named candidate operating-point record")
    a = ap.parse_args()
    if a.record_name and not (a.chop_state and a.record):
        ap.error("--record-name needs --chop-state and --record")
    out = HERE / (a.record_name or (f"probe-i533-{a.chop_state}.json" if a.chop_state else "record.json"))
    if a.chop_state and a.record and out.exists():
        ap.error(f"candidate record already exists: {out}")
    pin = json.load(open(REPO / "sim/pdk.json"))
    root, stamp = require_pinned_pdk(pin, a.pdk_root)
    ng = root / "libs.tech/ngspice"
    lib = ng / "sky130.lib.spice"
    netlist = REPO / (CHOP_OTA if a.chop_state else BASE_OTA)
    template = (HERE / "ota_fd_op.cir").read_text()
    if a.chop_state:
        template = held_ota(template, a.chop_state).replace(".endc", "print v(xota.pos) v(xota.neg)\n.endc")
    deck = template.replace("{{PDK_LIB}}", f'"{lib}"').replace("{{NETLIST}}", f'"{netlist}"')
    with tempfile.TemporaryDirectory() as td:
        d = pathlib.Path(td) / "deck.cir"
        d.write_text(deck)
        r = subprocess.run(["ngspice", "-b", str(d)], capture_output=True, text=True, cwd=ng)
    log = r.stdout + r.stderr
    vals = {k.lower(): float(v) for k, v in
            re.findall(r"^([@\w.()\[\]]+)\s*=\s*([-+0-9.e]+)\s*$", log, re.M)}
    dev = {}
    for k, v in vals.items():
        m = re.fullmatch(r"@m\.xota\.x(\w+)\.msky130_fd_pr__[np]fet_01v8\[(\w+)\]", k)
        if m:
            dev.setdefault(m.group(1), {})[m.group(2)] = v
    node = {k: vals.get(f"v({k})") for k in NODES}
    ivdd = vals.get("ivdd")
    if r.returncode or ivdd is None or None in node.values() or len(dev) != 23:
        print(log[-2000:], file=sys.stderr)
        return 1
    margins = {n: abs(p["vds"]) - p["vdsat"] for n, p in dev.items()}
    cm = 0.5 * (node["outp"] + node["outn"])
    checks = {
        "output_cm_within_50mV_of_vcm": abs(cm - VCM) <= CM_TOL,
        "outputs_symmetric_within_1mV": abs(node["outp"] - node["outn"]) <= SYM_TOL,
        "all_23_transistors_saturated": all(m > 0 for m in margins.values()),
        "ivdda_within_sanity_band": IVDD_BAND[0] <= ivdd <= IVDD_BAND[1],
    }
    if a.chop_state:
        pos, neg = vals.get("v(xota.pos)"), vals.get("v(xota.neg)")
        if pos is None or neg is None:
            print("REFUSE: missing chopper voltage", file=sys.stderr)
            return 1
        sign = 1 if a.chop_state == "straight" else -1
        checks["requested_chop_polarity"] = sign * (pos - neg) > 0.8 * 1.8
    ok = all(checks.values())
    ver = ngspice_version(log)
    rec = {
        "fixture": "operating-point smoke check, not a performance claim",
        "result_kind": "simulated (ngspice, transistor-level, single operating point)",
        "conditions": {"corner": "tt", "temp_C": 27, "vdda_V": 1.8, "vcm_V": VCM,
                       "ibias_uA": 5, "vin_diff_V": 0.0},
        "ngspice": ver,
        "pdk_sources_stamp": stamp,
        "model_sha256": {str(p.relative_to(root)): sha256(p) for p in [
            lib, ng / "corners/tt.spice",
            ng / "capacitors/sky130_fd_pr__model__cap_mim.model.spice",
            root / "libs.ref/sky130_fd_pr/spice/sky130_fd_pr__nfet_01v8__tt.pm3.spice",
            root / "libs.ref/sky130_fd_pr/spice/sky130_fd_pr__pfet_01v8__tt.pm3.spice"]},
        "deck_sha256": sha256(HERE / "ota_fd_op.cir"),
        "netlist_sha256": sha256(netlist),
        "nodes_V": {k: round(v, 4) for k, v in node.items()},
        "output_cm_V": round(cm, 4),
        "ivdda_uA": round(ivdd * 1e6, 2),
        "devices": {n: {"id_uA": round(p["id"] * 1e6, 2), "vds_V": round(p["vds"], 4),
                        "vdsat_V": round(p["vdsat"], 4), "sat_margin_V": round(margins[n], 4),
                        "gm_uS": round(p["gm"] * 1e6, 1)} for n, p in sorted(dev.items())},
        "checks": checks,
        "pass": ok,
    }
    if a.chop_state:
        rec["conditions"]["chop_state"] = a.chop_state
        rec["nodes_V"].update({"xota.pos": pos, "xota.neg": neg})
        rec["deck_sha256"] = hashlib.sha256(template.encode()).hexdigest()
        rec["fixture"] = "First-stage OTA in held phi2, saturation of the 23 continuously biased OTA devices"
    print(json.dumps({k: rec[k] for k in ("output_cm_V", "ivdda_uA", "checks", "pass")}, indent=2))
    if a.record:
        with out.open("x" if a.chop_state else "w") as f:
            f.write(json.dumps(rec, indent=2) + "\n")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
