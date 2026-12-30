#!/usr/bin/env python3
"""Nominal, deterministic clocked probes of the issue #533 first-stage candidate."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from typing import NamedTuple

import numpy as np

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(HERE))
from make_request import BW_HZ, FS_HZ, PHI2_COND_V, TPER
from chop_fixture import BASE_MODULATOR as BASE, CHOP_MODULATOR as CHOP, BASE_OTA as OTA
from settling_common import ngspice_version, require_pinned_stamp

TONE = "sim/modulator-tran/modulator_tran_long_ib10u.cir"
COMP = "design/modulator/comparator/comparator.spice"
GROUPS = {"pair": ("XM1", "XM2"), "sinks": ("XMN1", "XMN2"), "sources": ("XMP1", "XMP2")}
CLOCK_START = 10e-9
OFFSET = 0.5e-3
INJECT_AT = 8 * TPER
WARMUP = 16  # complete clocks discarded after the offset is applied
NODES = ("v(xmod.phi2)", "v(xmod.phi1e)", "v(o1d)", "v(xmod.xi1.sump)", "v(xmod.xi1.sumn)",
         "v(pana)", "v(xmod.dp)", "v(vinp)", "v(vinn)")
PHASES = ("v(xmod.xi1.xota.pos)", "v(xmod.xi1.xota.neg)")


def replace_line(text, pattern, replacement):
    text, count = re.subn(pattern, replacement, text, flags=re.MULTILINE)
    if count != 1:
        raise ValueError(f"expected one match for {pattern}, found {count}")
    return text


def offset_ota(netlist, group, sign, experiment, frozen):
    """Add noiseless differential series stimuli at the gates of one matched pair."""
    start = netlist.index(".subckt ota_chop ")
    end = netlist.index(".ends", start)
    cell = netlist[start:end]
    if frozen:
        # Same devices, DC bias and closed switches. Hold one legal orientation.
        cell = replace_line(cell, r"^xch .* chop_clock$",
                            "Bpos pos vssa V='v(vdda,vssa)'\nVposb posb vssa 0\n"
                            "Vneg neg vssa 0\nBnegb negb vssa V='v(vdda,vssa)'")
    for device, polarity in zip(GROUPS[group], (1, -1)):
        match = re.search(rf"^{device} \S+ (\S+) ", cell, flags=re.MULTILINE)
        if match is None:
            raise ValueError(f"missing gate for {device}")
        gate = match[1]
        node = f"{device}_test_gate"
        cell = cell[:match.start(1)] + node + cell[match.end(1):]
        amplitude = sign * polarity * OFFSET / 2
        if experiment == "offset":
            drive = f"PWL(0 0 {INJECT_AT:.12g} 0 {INJECT_AT + 1e-9:.12g} {amplitude:.12g})"
        else:
            drive = f"SIN(0 {amplitude:.12g} {BW_HZ:g} {INJECT_AT:.12g})"
        cell += f"Vtest_{device} {node} {gate} {drive}\n"
    return netlist[:start] + cell + netlist[end:]


def circuit(sources, candidate, experiment, group=None, sign=None, frozen=False):
    body = sources[TONE]
    mod = sources[CHOP if candidate else BASE]
    if candidate:
        body = replace_line(body, r"^(Xmod .*) modulator$", r"\1 modulator_chop")
    if experiment != "signal":
        # Preserve both stages, the comparator, DAC switches and clock loading.
        # Equal reference levels suppress divergent bit decisions in the
        # subtraction while leaving the nominal reference source impedance.
        for src in ("Vrefp", "Vrefn", "Vinp", "Vinn"):
            body = replace_line(body, rf"^({src} \S+ 0) .*$", r"\1 0.9")
        mod = offset_ota(mod, group, sign, experiment, frozen)
    if candidate and not frozen:
        # Choose the same divide-by-two startup polarity for +/- injection.
        body += "\n.nodeset v(xmod.xi1.xota.xch.sh)=1.8 v(xmod.xi1.xota.xch.q)=1.8 v(xmod.xi1.xota.xch.qb)=0\n"
    for file, cell in ((BASE, mod), (OTA, sources[OTA]), (COMP, sources[COMP])):
        body = replace_line(body, rf'^\.include "\.\./\.\./{re.escape(file)}"$', lambda _: cell)
    return body


def falling_edges(t, clock):
    hits = np.flatnonzero((clock[:-1] >= PHI2_COND_V) & (clock[1:] < PHI2_COND_V))
    return t[hits] + (t[hits + 1] - t[hits]) * (PHI2_COND_V - clock[hits]) / (clock[hits + 1] - clock[hits])


class Trace(NamedTuple):
    charge_V: np.ndarray
    samples: dict
    input_V: np.ndarray
    power_W: float
    body_sha256: str


def run_trace(directory, body, lib, count, candidate, frozen, step_ns):
    signals = NODES + (PHASES if candidate else ())
    vectors = " ".join(signals)
    stop = CLOCK_START + count * TPER
    deck = (f'* #533 nominal clocked probe\n.lib "{lib}" tt\n.temp 27\n' + body +
            f"\n.control\nset num_threads=1\nset wr_singlescale\nset wr_vecnames\nset numdgt=12\n"
            f"save {vectors}\ntran {step_ns:g}n {stop:.14g} 0 {step_ns:g}n\nwrdata trace.dat {vectors}\nquit\n.endc\n.end\n")
    with tempfile.TemporaryDirectory(dir=directory) as name:
        work = Path(name)
        (work / ".spiceinit").write_text("set num_threads=1\n")
        (work / "probe.cir").write_text(deck)
        with (work / "run.log").open("w") as log:
            result = subprocess.run(["ngspice", "-b", "probe.cir"], cwd=work, stdout=log,
                                    stderr=subprocess.STDOUT, timeout=3600)
        if result.returncode or not (work / "trace.dat").exists():
            raise RuntimeError((work / "run.log").read_text()[-3000:])
        d = np.loadtxt(work / "trace.dat", skiprows=1).T
    t, clk = d[:2]
    if not np.isfinite(d).all() or abs(t[-1] - stop) > 1e-13 or np.any(np.diff(t) <= 0):
        raise ValueError("incomplete or invalid transient")
    edges = falling_edges(t, clk)
    if len(edges) != count or np.max(abs(np.diff(edges) / TPER - 1)) > 0.01:
        raise ValueError("incomplete loaded phi2 apertures")
    values = {name: np.interp(edges, t, v) for name, v in zip(signals, d[1:])}
    # The bottom-plate sampling switch opens on phi1e. Read the driven
    # differential input at the last such edge before each integration ends.
    top_plate = falling_edges(t, d[NODES.index("v(xmod.phi1e)") + 1])
    prior = np.searchsorted(top_plate, edges) - 1
    if not len(top_plate) or np.any(prior[1:] < 0):
        raise ValueError("missing phi1e sampling edge")
    diff = d[NODES.index("v(vinp)") + 1] - d[NODES.index("v(vinn)") + 1]
    sampled_input = np.interp(top_plate[np.maximum(prior, 0)], t, diff)
    if candidate:
        pos, neg = (values[key] for key in PHASES)
        if not np.all(((pos > 1.6) & (neg < 0.2)) | ((neg > 1.6) & (pos < 0.2))):
            raise ValueError("chopper off or ambiguous at sampled aperture")
        high = pos > 1.6
        if (frozen and not np.all(high)) or (not frozen and np.any(high[1:] == high[:-1])):
            raise ValueError(f"unexpected chopper phase sequence (fixed={frozen}): {high.astype(int).tolist()}")
    q = values["v(o1d)"] - values["v(xmod.xi1.sump)"] + values["v(xmod.xi1.sumn)"]
    # Exactly count-1 complete clocks are available between the aperture edges.
    first = 7 if count < 80 else 23
    lo, hi = edges[first], edges[-1]
    inside = (t > lo) & (t < hi)
    window = np.r_[lo, t[inside], hi]
    power = np.r_[values["v(pana)"][first], d[NODES.index("v(pana)") + 1, inside], values["v(pana)"][-1]]
    p_avg = np.sum(np.diff(window) * (power[1:] + power[:-1]) / 2) / (hi - lo)
    return Trace(q, values, sampled_input, float(p_avg), hashlib.sha256(body.encode()).hexdigest())


def signal_result(trace):
    q = trace.charge_V
    n = np.arange(8, len(q))
    dac = np.where(trace.samples["v(xmod.dp)"] > 0.9, -1.2, 1.2)
    basis = np.column_stack((q[n-1], dac[n], trace.input_V[n], (-1.)**n, np.ones_like(n)))
    fit, _, rank, _ = np.linalg.lstsq(basis, q[n], rcond=None)
    if rank != basis.shape[1]:
        raise ValueError("signal fit is singular")
    return {"body_sha256": trace.body_sha256, "samples_in_fit": len(n), "p_ana_W": trace.power_W,
            **dict(zip(("retention", "k_dac", "k_in", "parity_V", "constant_V"), fit.tolist())),
            "fit_residual_rms_V": float(np.sqrt(np.mean((basis @ fit - q[n])**2)))}


def amplitudes(y):
    n = np.arange(len(y))
    carrier = np.exp(-2j * np.pi * BW_HZ / FS_HZ * n)
    return {"dc_V": float(np.mean(y)), "nyquist_peak_V": float(abs(np.mean(y * (-1.)**n))),
            "20kHz_peak_V": float(abs(2 * np.mean(y * carrier))) if len(y) % 256 == 0 else None}


def offset_result(plus, minus):
    if np.any((plus.samples[PHASES[0]] > 0.9) != (minus.samples[PHASES[0]] > 0.9)):
        raise ValueError("opposite initial chop polarity in +/- traces")
    n = 8 + WARMUP
    dq_p, dq_m = (np.diff(trace.charge_V)[n-1:] for trace in (plus, minus))
    out_p, out_m = (trace.samples["v(o1d)"][n:] for trace in (plus, minus))
    return {"body_sha256": [plus.body_sha256, minus.body_sha256], "samples": len(out_p),
            "across_Ci_increment": amplitudes((dq_p - dq_m) / 2),
            "stage1_output": amplitudes((out_p - out_m) / 2),
            "even_in_offset_stage1_output": amplitudes((out_p + out_m) / 2),
            "applied_positive_stage1_output": amplitudes(out_p)}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("experiment", choices=("signal", "offset", "band-edge"))
    ap.add_argument("--group", choices=GROUPS)
    ap.add_argument("--pdk-root")
    ap.add_argument("--max-step-ns", type=float, choices=(0.25, 0.5), default=0.25)
    ap.add_argument("--output", type=Path, required=True)
    a = ap.parse_args()
    if (a.group is None) != (a.experiment == "signal"):
        ap.error("--group selects a device pair for offset and band-edge probes only")
    if a.output.exists():
        ap.error(f"record already exists: {a.output}")
    pin = json.loads((REPO / "sim/pdk.json").read_text())
    root, stamp = require_pinned_stamp(pin, a.pdk_root)
    lib = (root / pin["variant"] / "libs.tech/ngspice/sky130.lib.spice").resolve(strict=True)
    sources = {f: (REPO / f).read_text() for f in (BASE, CHOP, OTA, COMP, TONE)}
    result = {"experiment": a.experiment, "group": a.group, "corner": "tt/1.800V/27C",
              "max_step_ns": a.max_step_ns, "pdk": stamp, "engine": ngspice_version(), "clock_Hz": FS_HZ,
              "shared_bias_uA": 10, "aperture_falling_V": PHI2_COND_V,
              "source_sha256": {f: hashlib.sha256(s.encode()).hexdigest() for f, s in sources.items()}}
    with tempfile.TemporaryDirectory() as tmp:
        if a.experiment == "signal":
            for name, candidate in (("baseline", False), ("chopped", True)):
                body = circuit(sources, candidate, a.experiment)
                result[name] = signal_result(run_trace(tmp, body, lib, 48, candidate, False, a.max_step_ns))
        else:
            result["differential_gate_peak_V"] = OFFSET
            count = 8 + WARMUP + (256 if a.experiment == "band-edge" else 32)
            for name, frozen in (("chopped", False), ("fixed_polarity", True)):
                runs = [run_trace(tmp, circuit(sources, True, a.experiment, a.group, sign, frozen),
                                  lib, count, True, frozen, a.max_step_ns) for sign in (1, -1)]
                result[name] = offset_result(*runs)
            key = "dc_V" if a.experiment == "offset" else "20kHz_peak_V"
            active, fixed = (result[k]["across_Ci_increment"][key] for k in ("chopped", "fixed_polarity"))
            result["increment_suppression_dB"] = 20 * np.log10(abs(fixed / active)) if fixed and active else None
    with a.output.open("x") as f:
        json.dump(result, f, indent=2, allow_nan=False)
        f.write("\n")


if __name__ == "__main__":
    main()
