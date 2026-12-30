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
from loop_model import F0_HZ
from chop_fixture import BASE_MODULATOR as BASE, CHOP_MODULATOR as CHOP, BASE_OTA as OTA, GROUPS
from settling_common import ngspice_version, require_pinned_stamp

TONE = "sim/modulator-tran/modulator_tran_long_ib10u.cir"
COMP = "design/modulator/comparator/comparator.spice"
CLOCK_START = 10e-9
OFFSET = 0.5e-3
INJECT_AT = 8 * TPER
WARMUP = 16  # complete clocks discarded after the offset is applied
PULSE_AT = INJECT_AT + WARMUP * TPER
PULSE_TAPS = 32
NODES = ("v(xmod.phi2)", "v(xmod.phi1e)", "v(o1d)", "v(xmod.xi1.sump)", "v(xmod.xi1.sumn)",
         "v(pana)", "v(xmod.dp)", "v(vinp)", "v(vinn)")
PHASES = ("v(xmod.xi1.xota.pos)", "v(xmod.xi1.xota.neg)")


def replace_line(text, pattern, replacement):
    text, count = re.subn(pattern, replacement, text, flags=re.MULTILINE)
    if count != 1:
        raise ValueError(f"expected one match for {pattern}, found {count}")
    return text


def offset_ota(netlist, group, sign, experiment, frozen, quadrature):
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
        if experiment in ("offset", "offset-startup"):
            drive = f"PWL(0 0 {INJECT_AT:.12g} 0 {INJECT_AT + 1e-9:.12g} {amplitude:.12g})"
        elif experiment == "impulse":
            drive = (f"PWL(0 0 {PULSE_AT:.12g} 0 {PULSE_AT + 1e-9:.12g} {amplitude:.12g} "
                     f"{PULSE_AT + TPER:.12g} {amplitude:.12g} {PULSE_AT + TPER + 1e-9:.12g} 0)")
        else:
            frequency = FS_HZ / 2 if experiment == "first-image" else BW_HZ
            # A quarter-period onset shift gives the second quadrature while
            # both sources are exactly zero before they turn on.
            delay = INJECT_AT + (0.25 / frequency if quadrature else 0)
            drive = f"SIN(0 {amplitude:.12g} {frequency:g} {delay:.12g})"
        cell += f"Vtest_{device} {node} {gate} {drive}\n"
    return netlist[:start] + cell + netlist[end:]


def circuit(sources, candidate, experiment, group=None, sign=None, frozen=False, quadrature=False, reverse=False):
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
        mod = offset_ota(mod, group, sign, experiment, frozen, quadrature)
    if candidate and not frozen:
        # Choose the same divide-by-two startup polarity for +/- injection.
        high, low = ("0", "1.8") if reverse else ("1.8", "0")
        body += (f"\n.nodeset v(xmod.xi1.xota.xch.sh)={high} v(xmod.xi1.xota.xch.q)={high} "
                 f"v(xmod.xi1.xota.xch.qb)={low}\n")
        if experiment in ("offset-startup", "impulse"):
            rail = "0" if reverse else "vdda"
            body += (f"Sinitial xmod.xi1.xota.xch.sh {rail} initial 0 prep\n"
                     "Vinitial initial 0 PWL(0 1 7n 1 8n 0)\n"
                     ".model prep sw vt=0.5 vh=0.1 ron=1 roff=1e15\n")
    for file, cell in ((BASE, mod), (OTA, sources[OTA]), (COMP, sources[COMP])):
        body = replace_line(body, rf'^\.include "\.\./\.\./{re.escape(file)}"$', lambda _: cell)
    return body


def falling_edges(t, clock):
    hits = np.flatnonzero((clock[:-1] >= PHI2_COND_V) & (clock[1:] < PHI2_COND_V))
    return t[hits] + (t[hits + 1] - t[hits]) * (PHI2_COND_V - clock[hits]) / (clock[hits + 1] - clock[hits])


class Trace(NamedTuple):
    apertures_s: np.ndarray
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
    return Trace(edges, q, values, sampled_input, float(p_avg), hashlib.sha256(body.encode()).hexdigest())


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
            "first_aperture_positive": bool(plus.samples[PHASES[0]][0] > 0.9),
            "across_Ci_increment": amplitudes((dq_p - dq_m) / 2),
            "stage1_output": amplitudes((out_p - out_m) / 2),
            "even_in_offset_stage1_output": amplitudes((out_p + out_m) / 2),
            "applied_positive_stage1_output": amplitudes(out_p)}


def signed_response(directory, sources, lib, args, frozen=False, quadrature=False, reverse=False):
    count = 8 + WARMUP + (256 if args.experiment == "band-edge" else 32)
    traces = []
    for sign in (1, -1):
        body = circuit(sources, True, args.experiment, args.group, sign, frozen, quadrature, reverse)
        traces.append(run_trace(directory, body, lib, count, True, frozen, args.max_step_ns))
    return offset_result(*traces)


def first_image(directory, sources, lib, args):
    """Resolve both quadratures of the first folding image at the real aperture."""
    runs = [signed_response(directory, sources, lib, args, quadrature=q) for q in (False, True)]
    # At fs/2 the two input phases can give different DC responses. The
    # squared complex gain uses both, as required for a stationary noise tone.
    return {"frequency_Hz": FS_HZ / 2, "differential_gate_peak_V": OFFSET,
            "sine": runs[0], "quarter_period_delayed_sine": runs[1],
            "increment_to_dc_V_per_V": float(np.hypot(
                *(r["across_Ci_increment"]["dc_V"] for r in runs)) / OFFSET)}


def startup_response(directory, sources, lib, args):
    runs = [signed_response(directory, sources, lib, args, reverse=r) for r in (False, True)]
    if runs[0]["first_aperture_positive"] == runs[1]["first_aperture_positive"]:
        raise ValueError("both starts converged to the same sampled divider polarity")
    by_start = {"straight" if run["first_aperture_positive"] else "crossed": run for run in runs}
    components = {}
    for quantity in ("across_Ci_increment", "stage1_output"):
        straight, crossed = (by_start[s][quantity]["dc_V"] for s in ("straight", "crossed"))
        components[quantity] = {"independent_of_start_V": 0.5 * (straight + crossed),
                                "changes_with_start_V": 0.5 * (straight - crossed)}
    return {"differential_gate_peak_V": OFFSET, "starts": by_start, "signed_mean_components": components}


def pulse_transfer(directory, sources, lib, args):
    """Signed response to one held input sample in each divider polarity."""
    runs = {}
    for state in ("straight_start", "crossed_start", "fixed_straight"):
        frozen = state == "fixed_straight"
        pair = []
        for sign in (1, -1):
            body = circuit(sources, True, "impulse", args.group, sign, frozen=frozen,
                           reverse=state == "crossed_start")
            pair.append(run_trace(directory, body, lib, 8 + WARMUP + PULSE_TAPS + 2,
                                  True, frozen, args.max_step_ns))
        pos, neg = pair
        phases = pos.samples[PHASES[0]] > 0.9
        if np.any(phases != (neg.samples[PHASES[0]] > 0.9)):
            raise ValueError("pulse signs began in different divide-by-two states")
        first = int(np.searchsorted(pos.apertures_s, PULSE_AT))
        if first != np.searchsorted(neg.apertures_s, PULSE_AT):
            raise ValueError("pulse signs fell on different loaded apertures")
        increments = np.diff(pos.charge_V - neg.charge_V) / (2 * OFFSET)
        taps = increments[first-1:first-1 + PULSE_TAPS]
        if len(taps) != PULSE_TAPS:
            raise ValueError("incomplete sampled pulse response")
        runs[state] = {"body_sha256": [t.body_sha256 for t in pair],
                       "first_pulse_aperture_positive": bool(phases[first]),
                       "first_pulse_aperture_delay_s": float(pos.apertures_s[first] - PULSE_AT),
                       "pre_pulse_max_abs_V_per_V": float(np.max(abs(increments[:first-1]))),
                       "increments_V_per_V": taps.tolist()}
    if runs["straight_start"]["first_pulse_aperture_positive"] == runs["crossed_start"]["first_pulse_aperture_positive"]:
        raise ValueError("both pulse experiments saw the same sampled chop state")
    # The ordinary (baseband-to-baseband) component of the period-two
    # linearization is the average of its two impulse kernels. A common
    # delay between stimulus and aperture cancels in the gain ratio.
    active = 0.5 * (np.array(runs["straight_start"]["increments_V_per_V"])
                    + runs["crossed_start"]["increments_V_per_V"])
    fixed = np.array(runs["fixed_straight"]["increments_V_per_V"])
    frequencies = np.geomspace(F0_HZ, BW_HZ, 257)
    basis = np.exp((-2j * np.pi / FS_HZ) * np.outer(frequencies, np.arange(PULSE_TAPS)))
    windows = {}
    for n in (PULSE_TAPS // 2, PULSE_TAPS):
        ratio = abs((basis[:, :n] @ active[:n]) / (basis[:, :n] @ fixed[:n]))
        if not np.all(np.isfinite(ratio)) or np.min(ratio) <= 0:
            raise ValueError("degenerate sampled pulse transfer")
        worst = int(np.argmax(ratio))
        reduction = -20 * np.log10(ratio)
        windows[str(n)] = {"min_reduction_dB": float(reduction[worst]),
                           "worst_frequency_Hz": float(frequencies[worst]),
                           "low_edge_dB": float(reduction[0]), "high_edge_dB": float(reduction[-1])}
    return {"differential_gate_peak_V": OFFSET, "pulse_start_s": PULSE_AT, "pulse_area_s": TPER,
            "input_ramp_s": 1e-9, "frequency_points": len(frequencies),
            "band_Hz": [F0_HZ, BW_HZ], "runs": runs, "finite_kernel": windows}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("experiment", choices=("signal", "offset", "band-edge", "first-image", "offset-startup", "impulse"))
    ap.add_argument("--group", choices=GROUPS)
    ap.add_argument("--pdk-root")
    ap.add_argument("--max-step-ns", type=float, choices=(0.25, 0.5), default=0.25)
    ap.add_argument("--polarity", choices=("both", "clocked", "fixed"), default="both",
                    help="select a signed pair for an offset or band-edge comparison")
    ap.add_argument("--output", type=Path, required=True)
    a = ap.parse_args()
    if (a.group is None) != (a.experiment == "signal"):
        ap.error("--group selects a device pair for a perturbation probe")
    if a.polarity != "both" and a.experiment not in ("offset", "band-edge"):
        ap.error("--polarity selects the signed runs of offset or band-edge")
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
        elif a.experiment == "impulse":
            result.update(pulse_transfer(tmp, sources, lib, a))
        elif a.experiment == "first-image":
            result.update(first_image(tmp, sources, lib, a))
        elif a.experiment == "offset-startup":
            result.update(startup_response(tmp, sources, lib, a))
        else:
            result["differential_gate_peak_V"] = OFFSET
            for name, frozen in (("chopped", False), ("fixed_polarity", True)):
                if a.polarity == "both" or (a.polarity == "fixed") == frozen:
                    result[name] = signed_response(tmp, sources, lib, a, frozen=frozen)
            if a.polarity == "both":
                key = "dc_V" if a.experiment == "offset" else "20kHz_peak_V"
                active, fixed = (result[k]["across_Ci_increment"][key] for k in ("chopped", "fixed_polarity"))
                result["increment_suppression_dB"] = 20 * np.log10(abs(fixed / active)) if fixed and active else None
            else:
                result["polarity_subset"] = a.polarity
    with a.output.open("x") as f:
        json.dump(result, f, indent=2, allow_nan=False)
        f.write("\n")


if __name__ == "__main__":
    main()
