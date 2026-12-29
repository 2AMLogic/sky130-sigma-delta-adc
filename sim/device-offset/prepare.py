"""Generate immutable klt requests for a device-level random input-offset campaign."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE.parent))
from settling_common import ANCHOR_POINTS, CAPACITY_WAIT_S, require_pinned_stamp, sha256

DUT = {
    "comparator": "design/modulator/comparator/comparator.spice",
    "ota": "design/ota/ota_fd.spice",
}
PORTS = {
    "comparator": "comparator vdda vssa clk vinp vinn outp outn",
    "ota": "ota_fd vdda vssa inp inn outp outn vcm ibias",
}
# Disjoint groups for the TT attribution. The generator checks the partition
# against the actual DUT so a change in device inventory cannot go unnoticed.
GROUPS = {
    "comparator": {
        "inputs": "XM_PINN XM_PINP", "loads": "XR_LP XR_LN",
        "steering": "XM_STN_P XM_STN_N", "latch": "XM_LATP_P XM_LATP_N",
        "reset": "XM_RST_P XM_RST_N", "absorbers": "XM_C1P XM_C1N",
        "tails_clock": "XM_PTAIL XM_TAIL2 XR_CLKS XM_CLKCAP",
    },
    "ota": {
        "inputs": "XM1 XM2", "sources": "XMP1 XMP2", "sinks": "XMN1 XMN2",
        "pcascodes": "XMPC1 XMPC2", "ncascodes": "XMNC1 XMNC2",
        "bias": "XMT XMB1 XMBP1 XMBN1 XMBP2 XMBCN XMBCP XMBN2",
        "cmfb": "XMCS XMCR XMCT XMCPS XMCPR XRcm1 XRcm2 XCff1 XCff2 XCcm XRz",
    },
}
SEED = 20261229
PILOT_N = 32
FULL_N = 200
CONTROL_N = 8
GROUP_N = 64
SEARCH_TOL_V = 10e-6
LIB = "libs.tech/ngspice/sky130.lib.spice"


def circuit(dut):
    # klt gates top-level X instances. Expose the body without re-netlisting
    # or rewriting a single device card. Node names are the subcircuit ports.
    lines = (ROOT / DUT[dut]).read_text().splitlines()
    start = lines.index(".subckt " + PORTS[dut])
    end = next(i for i in range(start + 1, len(lines)) if lines[i].startswith(".ends"))
    body = lines[start + 1:end]
    inventory = sorted(line.split()[0] for line in body if line.startswith("X"))
    groups = sorted(name for names in GROUPS[dut].values() for name in names.split())
    if groups != inventory:
        raise ValueError(f"{dut}: attribution groups must cover each device exactly once")
    return (HERE / f"{dut}.cir").read_text() + "\n" + "\n".join(body) + "\n"


def make_request(dut, mode, stamp_hash, points=None):
    if points is None:
        points = ANCHOR_POINTS if mode == "pilot" else ANCHOR_POINTS[:1]
    if mode in ("all", "off") and len(points) != 3:
        raise ValueError("production requests require the three selected anchors")
    mc = {"vary": "mismatch", "seed_scope": "point", "seed": SEED, "n": FULL_N}
    if mode == "pilot":
        mc.update(n=PILOT_N, seed=SEED - 1)
    elif mode == "off":
        mc.update(n=CONTROL_N, mismatch_scale=0)
    elif mode == "probe":
        mc["n"] = 1
    elif mode != "all":
        mc.update(n=GROUP_N, instances={"include": GROUPS[dut][mode].split()})
    op = {"kind": "op", "args": ""}
    if dut == "comparator":
        # Bound the indeterminate region at the decision deadline. The lower
        # bracket still decided negative, the upper already decided positive.
        analysis = {"kind": "tran", "args": "0.1n 90n 0 1n"}
        levels = [("neg_edge", "-0.5*v(vdda)"), ("pos_edge", "0.5*v(vdda)")]
    else:
        analysis = op
        levels = [("null_v", "0")]
    measurements = [{
        "name": name, "unit": "V",
        "search": {
            "source": "Vdrive", "lo": -0.08, "hi": 0.08, "tol": SEARCH_TOL_V,
            "max_iter": 16, "direction": "rising", "analysis": analysis,
            "predicate": {"expr": f"v(outp)-v(outn) > {level}", "at": "end"},
        },
    } for name, level in levels]
    return {
        "netlist": f"{dut}.cir", "engine": "ngspice",
        "backend": "local" if mode == "probe" else "batch",
        "models": {"pdk": "sky130A", "lib": LIB, "pdk_expect": {"stamp_sha256": stamp_hash}},
        "corners": {"units": [{"process": p + "_mm", "supply_v": {"vdda": v},
                               "temperature_c": t} for p, v, t in points]},
        "analysis": op, "measurements": measurements, "monte_carlo": mc,
        "options": {"timeout_s": 120, "threads_per_worker": 1, "ngspice_init": ["set numdgt=12"],
                    "require_pdk_match": mode != "probe"},
        "batch": {"job_ceiling_check": "split", "max_concurrent_jobs": 4,
                  "capacity_wait_s": CAPACITY_WAIT_S, "poll_timeout_s": 7200},
    }


def write_json(path, data):
    path.write_text(json.dumps(data, indent=2) + "\n")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("directory", type=Path, help="new directory for self-contained klt inputs")
    ap.add_argument("--probe", action="store_true", help="only one local TT sample per device")
    args = ap.parse_args()
    pin = json.loads((HERE.parent / "pdk.json").read_text())
    root, stamp = require_pinned_stamp(pin, None)
    pdk = root / pin["variant"]
    stamp_hash = hashlib.sha256(stamp.encode()).hexdigest()
    subprocess.run([ROOT / "design/modulator/comparator/wrap_comparator.sh", "--check"], check=True)
    decks = {dut: circuit(dut) for dut in DUT}
    args.directory.mkdir(parents=True, exist_ok=False)
    files = [*DUT.values(), "design/modulator/comparator/comparator_core.spice", "reuse.lock.json",
             "sim/pdk.json", "design/integrator/integrator.spice", "sim/bmodel/model.py"]
    identity = {"pdk_sources": stamp, "pdk_stamp_sha256": stamp_hash,
                "models_lib_sha256": sha256(pdk / LIB),
                "source_sha256": {name: sha256(ROOT / name) for name in files},
                "requests": {}}
    for dut, deck in decks.items():
        deck_file = args.directory / f"{dut}.cir"
        deck_file.write_text(deck)
        for mode in (["probe"] if args.probe else ["pilot", *GROUPS[dut]]):
            path = args.directory / f"{dut}-{mode}.json"
            write_json(path, make_request(dut, mode, stamp_hash))
            identity["requests"][path.stem] = {"request_sha256": sha256(path),
                                               "deck_sha256": sha256(deck_file)}
    write_json(args.directory / "inputs.json", identity)


if __name__ == "__main__":
    main()
