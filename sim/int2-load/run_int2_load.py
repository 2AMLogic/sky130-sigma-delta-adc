#!/usr/bin/env python3
"""int2 settling into the load it actually drives (issue #586). Simulated.

In the assembled modulator `o2p`/`o2n` connect to the comparator's input gates
and to nothing else off the integrator. This bench replaces the 1.1 pF bound of
`request_int2.json` with the comparator netlist itself plus a wiring cap, and
measures the comparator's input capacitance on its own. Three DR-002 full-grid
requests, at the 5 uA per OTA of DR-005 corrigendum 02:

  int2driven  integrator settling fixture, comparator on voutp/voutn, plus the
              layout extraction's wiring cap rounded up (0.12 pF per side)
  int2margin  the same with 0.25 pF, about twice the extracted wiring, for the
              lateral coupling the extraction does not model
  cmpcin      comparator alone, held in reset (the integrate phase): charge
              each input takes over the fixture's 0.45 V per-side step

The comparator clock falls together with the phi2 rise, so its reset kickback
lands wholly inside the integrate phase (the real clock has phi1 fall first).

    run_int2_load.py --write-inputs   regenerate the committed decks/requests
    run_int2_load.py --probe          tt/27C/1.8V, local, nothing written
    run_int2_load.py --record         45 corners x 3 on the batch fleet
"""
import argparse, json, pathlib, sys, tempfile

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(HERE.parent))
SETTLING = HERE.parent / "integrator-settling"
sys.path.insert(0, str(SETTLING))
sys.path.insert(0, str(HERE))
from make_request import MEASUREMENTS, T_END
import run_settling as rs
import settling_common as sc

IBIAS_UA = "5"
WIRING = {"int2driven": "0.12p", "int2margin": "0.25p"}
VARIANTS = (*WIRING, "cmpcin")
COMPARATOR = "design/modulator/comparator/comparator.spice"
PEX = "sim/modulator-pex/modulator.pex.spice"
O2_NETS = ("VINP|outp|voutp", "VINN|outn|voutn")
STEP_V, RAMP_S = 0.45, 50e-9
NETLISTS = {
    "integrator_settling": {**rs.NETLISTS, "comparator_netlist_sha256": COMPARATOR},
    "cmpcin": {"comparator_netlist_sha256": COMPARATOR},
}
CIN_KEYS = ("cin_p", "cin_n", "cpeak_p", "cpeak_n")


def netlists(v):
    return NETLISTS["cmpcin" if v == "cmpcin" else "integrator_settling"]


def deck_name(v):
    return f"{v}.cir" if v == "cmpcin" else f"integrator_settling_{v}.cir"


def extracted_wiring_cap(path=REPO / PEX):
    """Per-side capacitance (F) the extraction puts on int2's two output nets,
    for a differential swing (the o2p-o2n coupling counts twice)."""
    total, mutual = dict.fromkeys(O2_NETS, 0.0), 0.0
    for line in pathlib.Path(path).read_text().splitlines():
        f = line.split()
        if len(f) != 4 or f[0][0] not in "Cc":
            continue
        ends = {n.split("__t")[0] for n in f[1:3]}
        for net in ends & set(O2_NETS):
            total[net] += float(f[3])
        if ends == set(O2_NETS):
            mutual += float(f[3])
    return {net: c + mutual for net, c in total.items()}


def settling_deck(v):
    load = WIRING[v]
    text = (SETTLING / "integrator_settling.cir.tmpl").read_text()
    text = (text.replace("@VARIANT@", v).replace("@IBIAS_UA@", IBIAS_UA).replace("@LOAD@", load)
            .replace("@LOADNOTE@", f"{load} wiring + the comparator input itself (issue #586)"))
    return text + f""".include "../../{COMPARATOR}"
* comparator clock: evaluate until it falls with the phi2 edge, then reset
Bclkc clkc 0 V='v(vdda)*(1 - min(max((time-34.9n)/0.2n,0),1))'
Xcmp vdda 0 clkc voutp voutn outp outn comparator
"""


def cin_deck():
    ramp = f"min(max((time-10n)/{RAMP_S * 1e9:g}n,0),1)"
    return f"""* Comparator input charge, reset (clk low = the integrate phase), issue #586.
* Inputs ramp 0.9 V -> 0.9 +/- {STEP_V} V in {RAMP_S * 1e9:g} ns.
.include "../../{COMPARATOR}"
Vdda vdda 0 1.8
Vclk clk 0 0
Bvp vinp 0 V='0.9 + {STEP_V}*{ramp}'
Bvn vinn 0 V='0.9 - {STEP_V}*{ramp}'
Vsp vinp gp 0
Vsn vinn gn 0
Xcmp vdda 0 clk gp gn outp outn comparator
"""


def cin_measurements():
    out = []
    for side, sign in (("p", ""), ("n", "-")):
        i = f"i(vs{side})"
        out.append({"name": f"cin_{side}", "unit": "F",
                    "expr": f"{sign}integ({i})[length({i})-1]/{STEP_V}"})
        out.append({"name": f"cpeak_{side}", "unit": "F",
                    "expr": f"vecmax(abs({i}))/{STEP_V / RAMP_S:g}"})
    return out


def write_inputs(directory):
    for v in VARIANTS:
        cin = v == "cmpcin"
        (directory / deck_name(v)).write_text(cin_deck() if cin else settling_deck(v))
        req = sc.request(deck_name(v), cin_measurements() if cin else MEASUREMENTS,
                         150e-9 if cin else T_END, timeout_s=60 if cin else 120,
                         poll_timeout_s=7200)
        (directory / f"request_{v}.json").write_text(json.dumps(req, indent=2) + "\n")


def shas(v):
    return {**sc.shas(HERE / f"request_{v}.json", HERE / deck_name(v)),
            **{k: sc.sha256(REPO / p) for k, p in netlists(v).items()}}


def summarize_cin(corners):
    values = {k: [(c[k], cid) for cid, c in corners.items() if c.get(k) is not None]
              for k in CIN_KEYS}
    return {"corner_count": len(corners),
            **{f"{k}_range_F": [min(x), max(x)] for k, x in values.items() if x}}


def admit(v, result, submitted, pin, probe):
    """Same identity and coverage gates as run_settling, for this bench's files."""
    rep = {"environment": {k: result.get(k) for k in ("netlist_sha256", "netlist_closure", "remote")},
           "provenance": result.get("provenance")}
    bad = sc.report_identity_problems(rep, {p: submitted[k] for k, p in netlists(v).items()},
                                      pin, deck_sha256=submitted["deck_sha256"])
    expected = rs.expected_corners(probe)
    got = {cid: coords for cid, *coords in result.get("corner_identities") or []}
    if got != expected or result["corners"].keys() != expected.keys():
        bad.append(f"did not return each of the {len(expected)} requested corners once")
    keys = CIN_KEYS if v == "cmpcin" else ("err_phase", "end_ripple_rel", "step_err_vs_ideal")
    if any(c.get(k) is None for c in result["corners"].values() for k in keys):
        bad.append("a corner is missing a measurement")
    if bad:
        print(f"REFUSE: {v}: {'; '.join(bad)}", file=sys.stderr)
    return not bad


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pdk-root")
    ap.add_argument("--write-inputs", action="store_true")
    ap.add_argument("--probe", action="store_true")
    ap.add_argument("--record", action="store_true")
    ap.add_argument("--record-name", default="record-i586-int2-load.json")
    a = ap.parse_args()
    if a.write_inputs:
        write_inputs(HERE)
        return 0
    pin = json.load(open(REPO / "sim/pdk.json"))
    root, stamp = sc.require_pinned_stamp(pin, a.pdk_root)
    out = HERE / a.record_name
    if sc.refuse_existing_output(a.record, out):
        return 2
    submitted = {v: {**shas(v), "pdk_sources_stamp": stamp} for v in VARIANTS}
    results = {}
    with tempfile.TemporaryDirectory(dir=HERE.parent, prefix=".int2-load-") as tmp:
        tmp = pathlib.Path(tmp)
        for v in VARIANTS:
            cin = v == "cmpcin"
            saved = None if a.probe else sc.load_partial(HERE / ".partials" / f"{v}.json", submitted[v])
            if saved and admit(v, saved, submitted[v], pin, False):
                results[v] = saved
                continue
            got = sc.run_klt(HERE / f"request_{v}.json", a.probe, tmp, v,
                             HERE / f"probe_request_{v}.json", pdk_root=root if a.probe else None,
                             artifacts_dir=None if a.probe else HERE / ".artifacts",
                             keys=CIN_KEYS if cin else sc.KEYS)
            if got is None:
                continue
            rep, corners = got
            env = rep.get("environment") or {}
            result = {**submitted[v], **rs.report_fields(rep), "remote": env.get("remote"),
                      "corners": corners,
                      "summary": summarize_cin(corners) if cin else sc.summarize(corners)}
            if shas(v) != {k: x for k, x in submitted[v].items() if k != "pdk_sources_stamp"}:
                print(f"REFUSE: {v} inputs changed during the run", file=sys.stderr)
                continue
            if not admit(v, result, submitted[v], pin, a.probe):
                continue
            results[v] = result
            if not a.probe:
                sc.save_partial(HERE / ".partials" / f"{v}.json", result)
    for v, r in results.items():
        print(v, json.dumps(r["corners"] if a.probe else r["summary"]))
    if sc.refuse_missing_variants(VARIANTS, results):
        return 1
    if not a.record:
        return 0
    wiring = extracted_wiring_cap()
    rec = {
        "fixture": "int2 settling into its assembled integrate-phase load (issue #586)",
        "result_kind": "simulated (ngspice, transistor-level schematic netlists; wiring cap "
                       "read from the layout extraction)",
        "conditions": {"ibias_uA": float(IBIAS_UA), "phase_ns": 97.66,
                       "wiring_cap_per_side": WIRING,
                       "comparator_clock": "falls with the phi2 edge",
                       "cin_step_V_per_side": STEP_V, "cin_ramp_s": RAMP_S,
                       "corner_set": "DR-002 full grid, 5 process x 3 T x 3 Vdda"},
        "extraction": {"netlist": PEX, "sha256": sc.sha256(REPO / PEX),
                       "cap_per_side_F": wiring},
        "pass_criterion": "int2driven and int2margin: err_phase <= 1e-4 at 97.66 ns plus both "
                          "reference-validity gates, every corner",
        "pdk_sources_stamp": stamp,
        "klt": sc.klt_version(results["int2driven"].get("provenance")),
        "variants": results,
        "pass": all(results[v]["summary"]["pass"] == results[v]["summary"]["corner_count"]
                    for v in WIRING),
    }
    with out.open("x") as f:
        f.write(json.dumps(rec, indent=2) + "\n")
    print(f"wrote {out.name}: pass={rec['pass']}")
    return 0 if rec["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
