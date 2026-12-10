#!/usr/bin/env python3
"""OTA resize screening for issue #143, at one local corner (design aid, T).

The issue asks for an attempted OTA geometry, its simulated noise improvement
and its area / settling / power trade-offs BEFORE anything is retained. This
tool answers that question at the DR-002 anchor (tt / 1.800 V / 27 C) on the
committed accumulating probe (`integrator_noise_ampq.cir`, issue #140), one
candidate at a time, each as a raw local `ngspice -b`:

- the per-device, per-mechanism (flicker vs thermal + shot) integrated noise
  of the SAME static phi2 state, in several bands, so the flicker is read in
  DR-009's component grading band and the white part is split at the clock's
  Nyquist edge (only noise above it folds; `sim/modulator-noise/README.md`);
- the operating point (gm of the input pair and the sinks, the input-pair gate
  capacitance that loads the summing node, the supply current);
- the committed `sim/ota-settling` step (same deck, same measurement
  expressions), because a larger input pair is a larger summing-node Cp.

Each candidate runs at two bias points: the standalone bench bias (5 uA into
the OTA's `ibias`, what `record-i456.json` and the settling records used) and
the assembled one (2.5 uA per OTA: the modulator feeds 5 uA into one node that
both OTAs' `XMB1` diodes share, `design/modulator/modulator.spice`).

A candidate is the committed `design/ota/ota_fd.spice` with W and L of named
instances replaced; the diffusion geometry (ad, as, pd, ps, nrd, nrs) is
re-derived from the new W with the rule the committed netlist itself was
generated with, and `test_screen_resize.py` checks that rule reproduces every
committed value before trusting it on a candidate.

It is a single-corner local probe under the host rules (no grid, no batch
submit), it writes no `record-*.json`, and nothing it prints is a spec verdict:
the assembled, 45-corner DR-009 grade is `sim/modulator-noise/`.
"""
import argparse
import json
import math
import pathlib
import re
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
import make_request as mk  # noqa: E402
import run_noise as rn  # noqa: E402
from settling_common import (join_continuations, ngspice_version,  # noqa: E402
                             refuse_existing_output, require_pinned_pdk,
                             settling_measurements, sha256)

OTA_NETLIST = REPO / "design/ota/ota_fd.spice"
NOISE_DECK = HERE / "integrator_noise_ampq.cir"
SETTLING_DECK = REPO / "sim/ota-settling/ota_fd_step.cir"
OTA_INCLUDE = '.include "../../design/ota/ota_fd.spice"'
IBIAS_LINE = "Ibias vdda ibias 5u"

CORNER = "tt/1.800V/27C"
ANCHOR_TEMP_C = 27

# The two bias points, in ampere into one OTA's `ibias` pin.
BIASES = {"standalone_5uA": 5.0e-6, "assembled_2p5uA": 2.5e-6, "standalone_10uA": 10.0e-6}
DEFAULT_BIASES = ("standalone_5uA", "assembled_2p5uA")

FS_HZ = 5.12e6                    # spec row 5
OSR = 128                         # spec row 4
F_GRADE = 80000.0 / 2.0 ** 16     # DR-009 grading-band lower edge, fout / 2^16
FLICKER_LINE_V2 = 1.43e-10        # DR-009, both OTAs combined
AMP_THERMAL_LINE_V2 = 4.5e-10     # DR-009, both OTAs and their phi2 switches

# tag, lo, hi. `grade` is DR-009's component band; `baseband` and `audio`
# match the committed bench's two lower edges; `subnyquist` and `folded`
# split the above-band part at fs/2, because a sampled sequence only folds
# the power above the Nyquist edge and passes the rest at its own frequency.
BANDS = (("grade", F_GRADE, mk.BW_HZ),
         ("baseband", mk.F_LO, mk.BW_HZ),
         ("audio", mk.AUDIO_LO_HZ, mk.BW_HZ),
         ("subnyquist", mk.BW_HZ, FS_HZ / 2.0),
         ("folded", FS_HZ / 2.0, mk.F_HI),
         ("full", mk.F_LO, mk.F_HI))
OUTPUTS = (("nqci", "v(nqci)"), ("vod", "v(vod)"))
ABOVE_BAND_CLOSURE_TOL = 1e-2   # see screen_one(): residual carried, not refused

PAIR = ("XM1", "XM2")            # input pair: flicker at the summing node
SINKS = ("XMN1", "XMN2")         # NMOS bottom sinks: flicker at the output nodes
FOUR = PAIR + SINKS              # the four devices #140's split names


# --- candidate netlists -----------------------------------------------------
def diffusion(w_um):
    """sky130 xschem's per-finger diffusion geometry for a W-wide, nf=1 device.

    The rule the committed netlist carries (ad = as = 0.29 W, pd = ps = 2 W +
    0.58, nrd = nrs = 0.29 / W); `test_committed_geometry_follows_the_rule`
    proves it against every committed device before a candidate relies on it.
    """
    return {"ad": 0.29 * w_um, "as": 0.29 * w_um,
            "pd": 2.0 * w_um + 0.58, "ps": 2.0 * w_um + 0.58,
            "nrd": 0.29 / w_um, "nrs": 0.29 / w_um}


_INSTANCE = re.compile(r"^X(\S+)\s")


def ota_instances(netlist=OTA_NETLIST):
    """{instance: {token: value}} for every device line of the OTA netlist."""
    out = {}
    for line in join_continuations(pathlib.Path(netlist).read_text()):
        m = _INSTANCE.match(line)
        if m:
            out[f"X{m.group(1)}"] = dict(t.split("=", 1) for t in line.split()[1:] if "=" in t)
    return out


def candidate_netlist(overrides, base=OTA_NETLIST):
    """`base` with W / L of the named instances replaced, geometry re-derived.

    `overrides` is {instance: (W_um, L_um)}. Every other token of the line,
    the node order, the model and every other instance are untouched, so a
    candidate differs from the committed cell by exactly the named geometry.
    """
    out = []
    for line in join_continuations(pathlib.Path(base).read_text()):
        m = _INSTANCE.match(line)
        if m and f"X{m.group(1)}" in overrides:
            name = f"X{m.group(1)}"
            w, l = overrides[name]
            toks = line.split()
            geo = {"W": w, "L": l, **diffusion(w)}
            for i, t in enumerate(toks):
                k, eq, _ = t.partition("=")
                if eq and k in geo:
                    toks[i] = f"{k}={geo[k]:.10g}"
            line = " ".join(toks)
        out.append(line)
    return "\n".join(out) + "\n"


def scaled(names, factor, instances=None):
    """{name: (W x factor, L x factor)}: more area at the same current density."""
    inst = instances or ota_instances()
    return {n: (float(inst[n]["W"]) * factor, float(inst[n]["L"]) * factor) for n in names}


def widened(names, factor, instances=None):
    """{name: (W x factor, L unchanged)}: more area at the same channel length."""
    inst = instances or ota_instances()
    return {n: (float(inst[n]["W"]) * factor, float(inst[n]["L"])) for n in names}


def all_l05(instances=None):
    """Every OTA instance drawn at L = 0.5 um (all but the two cascode diodes)."""
    inst = instances or ota_instances()
    return tuple(n for n, t in inst.items() if float(t["L"]) == 0.5)


def candidates():
    """The screened geometries. `base` is the committed cell, unmodified."""
    return {
        "base": {},
        "pair-w4": widened(PAIR, 4.0),
        "pair-l1": scaled(PAIR, 2.0),
        "pair-l2": scaled(PAIR, 4.0),
        "sink-l1": scaled(SINKS, 2.0),
        "sink-l2": scaled(SINKS, 4.0),
        "four-l1": scaled(FOUR, 2.0),
        "pair-l1_sink-l2": {**scaled(PAIR, 2.0), **scaled(SINKS, 4.0)},
        "pair-l2_sink-l2": {**scaled(PAIR, 4.0), **scaled(SINKS, 4.0)},
        "all-l1": scaled(all_l05(), 2.0),
    }


# --- decks ------------------------------------------------------------------
def _bind(deck_text, ota_path, ibias_a):
    if OTA_INCLUDE not in deck_text:
        raise ValueError("deck no longer includes design/ota/ota_fd.spice the way this tool rewrites it")
    if IBIAS_LINE not in deck_text:
        raise ValueError("deck no longer carries `Ibias vdda ibias 5u` the way this tool rewrites it")
    return deck_text.replace(OTA_INCLUDE, f'.include "{pathlib.Path(ota_path).resolve()}"')


def _mos(inst, model, param):
    """One operating-point parameter of a core MOSFET inside the sky130 wrapper."""
    return f"@m.xint.xota.x{inst}.msky130_fd_pr__{model}[{param}]"


OP_PARAMS = {
    "gm_input_pair_s": _mos("m1", "nfet_01v8", "gm"),
    "gm_sink_s": _mos("mn1", "nfet_01v8", "gm"),
    "gm_top_source_s": _mos("mp1", "pfet_01v8", "gm"),
    "cgs_input_pair_f": _mos("m1", "nfet_01v8", "cgs"),
    "cgd_input_pair_f": _mos("m1", "nfet_01v8", "cgd"),
    "i_vdda_a": "i(vdda)",
    "v_out_cm_v": "(v(voutp)+v(voutn))/2",
    "vdsat_margin_top_source_v": f"{_mos('mp1', 'pfet_01v8', 'vds')}-{_mos('mp1', 'pfet_01v8', 'vdsat')}",
    "vdsat_margin_sink_v": f"{_mos('mn1', 'nfet_01v8', 'vds')}-{_mos('mn1', 'nfet_01v8', 'vdsat')}",
    "vdsat_margin_pmos_cascode_v": f"{_mos('mpc1', 'pfet_01v8', 'vds')}-{_mos('mpc1', 'pfet_01v8', 'vdsat')}",
    "vdsat_margin_nmos_cascode_v": f"{_mos('mnc1', 'nfet_01v8', 'vds')}-{_mos('mnc1', 'nfet_01v8', 'vdsat')}",
    "vdsat_margin_input_pair_v": f"{_mos('m1', 'nfet_01v8', 'vds')}-{_mos('m1', 'nfet_01v8', 'vdsat')}",
}


def noise_deck(pdk_lib, ota_path, ibias_a, bands=BANDS, outputs=OUTPUTS):
    """The committed ampq deck bound to `ota_path`, wrapped for a raw ngspice run.

    Same circuit, same probes and the same sweep density (20 points per
    decade) as the grid deck; each band is its own `noise` command because
    ngspice integrates from the start of its own sweep.
    """
    body = _bind(NOISE_DECK.read_text(), ota_path, ibias_a).replace(IBIAS_LINE, f"Ibias vdda ibias {ibias_a:g}")
    out = ["* generated by screen_resize.py; not committed.",
           f'.lib "{pdk_lib}" tt', f".temp {ANCHOR_TEMP_C:g}", body,
           ".control", "set numdgt=12", "set width=500", "op", "echo @@OP"]
    out += [f"let {k} = {v}" for k, v in OP_PARAMS.items()]
    out += [f"print {' '.join(OP_PARAMS)}"]
    for tag, node in outputs:
        for b, lo, hi in bands:
            out += [f"noise {node} Vinp dec {mk.PTS_PER_DECADE} {lo:.10g} {hi:.10g} {rn.DEV_PTS_PER_SUMMARY}",
                    f"echo @@BLOCK {b}_{tag}", "print all"]
    out += [".endc", ".end", ""]
    return "\n".join(out)


# The committed `sim/ota-settling` bench timing (make_request.py there), so
# the candidate's step is read exactly where the record's step is read.
T_STEP, T_PHASE, T_END, IDEAL_DV = 3.0e-9, 97.66e-9, 300e-9, 0.9
SETTLING_KEYS = ("err_phase", "t_1e4", "t_1e3", "slope_pk", "t_slew", "slew_frac",
                 "end_ripple_rel", "step_err_vs_ideal", "vod_end")


def settling_deck(pdk_lib, ota_path, ibias_a):
    body = _bind(SETTLING_DECK.read_text(), ota_path, ibias_a).replace(IBIAS_LINE, f"Ibias vdda ibias {ibias_a:g}")
    meas = settling_measurements(t_step=T_STEP, t_sample=T_STEP + T_PHASE, t_end=T_END,
                                 t_slew0=T_STEP + 0.3e-9, ideal_dv=IDEAL_DV, err_max=1e-4,
                                 ripple_max=1e-3, ideal_tol=0.05)
    out = [f'.lib "{pdk_lib}" tt', f".temp {ANCHOR_TEMP_C:g}", body,
           ".control", "set numdgt=12", "set width=500", "tran 10p 300n 0 0.1n"]
    out += [f"let {m['name']} = {m['expr']}" for m in meas]
    out += [f"print {' '.join(SETTLING_KEYS)}", ".endc", ".end", ""]
    return "\n".join(out)


def run_ngspice(deck_text):
    deck = pathlib.Path(tempfile.mkdtemp(prefix="screen-resize-")) / "deck.cir"
    deck.write_text(deck_text)
    r = subprocess.run(["ngspice", "-b", str(deck)], capture_output=True, text=True, cwd=str(HERE))
    return r.stdout + "\n" + r.stderr


# --- parsing ----------------------------------------------------------------
_SCALAR = re.compile(r"^\s*(.+?)\s*=\s*([-\d.eE+]+)\s*$")
_LEAF = re.compile(r"^onoise_total\.m\.((?:\w+\.)+)\w+\.(\w+)\s*=\s*([-\d.eE+]+)\s*$")


def parse_device_mechanism(text):
    """{block tag: {(instance, mechanism): V^2}} from the same `print all` blocks.

    run_noise.parse_device_print keeps per-device and per-mechanism totals
    only; the floor OUTSIDE the four dominant devices has to be read per
    mechanism in the above-band blocks too, where flicker is no longer ~100 %
    of each device's contribution. Same RMS-in-volts reading, squared here.
    """
    out, cur = {}, None
    for raw in text.splitlines():
        ln = raw.strip()
        if ln.startswith("@@BLOCK"):
            cur = out.setdefault(ln.split()[1], {})
            continue
        m = _LEAF.match(ln)
        if m is None or cur is None:
            continue
        path, mech = m.group(1).rstrip(".").split("."), m.group(2)
        if mech not in rn.DEV_MECHANISMS:
            continue
        # `m.<flat.instance.path>.m<model>` -> the instance path alone, keyed
        # exactly as run_noise.parse_device_print keys its per-device totals.
        inst = ".".join(path)
        key = (inst, mech)
        cur[key] = cur.get(key, 0.0) + float(m.group(3)) ** 2
    return out


def parse_scalars(text, marker, names):
    """{name: value} from the `print` that follows `echo @@<marker>`."""
    # ngspice -b lower-cases every name it prints, so the match is on the
    # lower-cased key and the result is keyed by the caller's own spelling.
    wanted = {n.lower(): n for n in names}
    out, on = {}, False
    for raw in text.splitlines():
        ln = raw.strip()
        if ln.startswith("@@"):
            parts = ln.lstrip("@").lower().split(None, 1)
            on = (parts[1] if len(parts) > 1 else parts[0]) == marker.lower()
            continue
        if not on:
            continue
        m = _SCALAR.match(ln)
        if m and m.group(1).lower() in wanted:
            out[wanted[m.group(1).lower()]] = float(m.group(2))
    return out


GROUPS = (("input_pair", tuple(f"xint.xota.{n.lower()}" for n in PAIR)),
          ("nmos_sinks", tuple(f"xint.xota.{n.lower()}" for n in SINKS)))


def group_of(instance):
    for g, members in GROUPS:
        if instance in members:
            return g
    if ".xota." in f".{instance}.":
        return "ota_other"
    return "cell_switches_and_passives"


# Bands whose per-device lists the screen keeps: the two the first-stage
# estimate reads per device (the grading band and the power that folds). The
# other bands keep their totals and device groups only, which is what made
# the committed screen 3 MB before this cut.
KEEP_DEVICE_BANDS = ("grade", "folded")


def band_summary(block, keep_devices=True):
    """One band's flicker / thermal split, total and by device group, in V^2."""
    dev, mech = block["devices"], block["by_mechanism_V2"]
    flick = mech.get(rn.DEV_FLICKER, 0.0)
    by_group = {}
    for inst, v in dev.items():
        g = group_of(inst)
        by_group[g] = by_group.get(g, 0.0) + v
    return {"total_V2": block["total_V2"], "flicker_V2": flick,
            # total minus the flicker leaves, so the two mechanisms add up to
            # the plot's own total exactly: in the above-band blocks the
            # sum of squares of the leaves misses that total by up to ~1 %
            # (closure_*_rel beside), and the residual is left on the
            # thermal side rather than hidden.
            "thermal_and_shot_V2": block["total_V2"] - flick,
            "flicker_share": flick / block["total_V2"] if block["total_V2"] else None,
            "closure_devices_rel": block["closure_devices_rel"],
            "closure_mechanisms_rel": block["closure_mechanisms_rel"],
            "by_group_V2": dict(sorted(by_group.items(), key=lambda kv: -kv[1])),
            **({"devices_V2": dict(sorted(dev.items(), key=lambda kv: -kv[1])),
                "flicker_by_device_V2": dict(sorted(block["flicker_by_device_V2"].items(),
                                                    key=lambda kv: -kv[1]))} if keep_devices else {})}


def project(bands_raw, referral_v, osr=OSR):
    """The two DR-009-style first-stage estimates from the nqci band integrals.

    Referred to the integrator input by `referral_v` (1/C1), i.e. to the
    converter input through a unity signal transfer: the sizing estimate of
    DR-009, not the assembled verdict. The folded term is the uniform-image
    estimate (power above fs/2 lands white at 1/OSR); where above fs/2 that
    power sits is not measured, so it can be up to fs/(fs/2 - BW) = 2.016x
    larger in band if the density does not rise above fs/2 (see
    `sim/modulator-noise/loop_model.py:fold_upper_factor`), and it is not
    bounded here. The screen ranks candidates against each other; it does
    not grade a line.

    A sampled sequence folds only the source power above fs/2 (1/OSR of it
    lands in band); the power between BW and fs/2 stays at its own frequency,
    outside the band. So:

    flicker_grade_V2  = flicker in [F_GRADE, BW] + flicker above fs/2 / OSR
    thermal_inband_V2 = thermal in [1 Hz, BW]   + thermal above fs/2 / OSR

    `*_archive_V2` is the link record-i456.json uses instead: baseband +
    everything above BW / OSR, which also folds [BW, fs/2].
    """
    g = referral_v ** 2
    bb = bands_raw["baseband_nqci"]
    out = {
        "flicker_grade_band_V2": bands_raw["grade_nqci"]["flicker_V2"] * g,
        "flicker_subnyquist_V2": bands_raw["subnyquist_nqci"]["flicker_V2"] * g,
        "flicker_folded_V2": bands_raw["folded_nqci"]["flicker_V2"] * g,
        "flicker_baseband_band_V2": bb["flicker_V2"] * g,
        "thermal_baseband_band_V2": bb["thermal_and_shot_V2"] * g,
        "thermal_subnyquist_V2": bands_raw["subnyquist_nqci"]["thermal_and_shot_V2"] * g,
        "thermal_folded_V2": bands_raw["folded_nqci"]["thermal_and_shot_V2"] * g,
    }
    out["flicker_grade_V2"] = out["flicker_grade_band_V2"] + out["flicker_folded_V2"] / osr
    out["flicker_baseband_V2"] = (out["flicker_baseband_band_V2"]
                                  + out["flicker_subnyquist_V2"] + out["flicker_folded_V2"])
    out["thermal_inband_V2"] = out["thermal_baseband_band_V2"] + out["thermal_folded_V2"] / osr
    out["thermal_inband_archive_V2"] = (out["thermal_baseband_band_V2"]
                                        + (out["thermal_subnyquist_V2"] + out["thermal_folded_V2"]) / osr)
    for key, line in (("flicker_grade", FLICKER_LINE_V2), ("flicker_baseband", FLICKER_LINE_V2),
                      ("thermal_inband", AMP_THERMAL_LINE_V2),
                      ("thermal_inband_archive", AMP_THERMAL_LINE_V2)):
        v = out[f"{key}_V2"]
        out[f"{key}_margin_db"] = 10.0 * math.log10(line / v) if v > 0 else None
    out["flicker_outside_four_devices"] = {}
    for band in ("grade", "folded"):
        devs = bands_raw[f"{band}_nqci"]["flicker_by_device_V2"]
        four = sum(devs.get(f"xint.xota.{n.lower()}", 0.0) for n in FOUR)
        out["flicker_outside_four_devices"][f"{band}_V2"] = max(
            bands_raw[f"{band}_nqci"]["flicker_V2"] - four, 0.0) * g
    return out


# --- the screen -------------------------------------------------------------
def gate_area_um2(text):
    """Sum of W x L x m over the OTA's MOSFETs, and the four named devices' share."""
    tot, four = 0.0, 0.0
    for line in join_continuations(text):
        m = _INSTANCE.match(line)
        if not m:
            continue
        t = dict(x.split("=", 1) for x in line.split()[1:] if "=" in x)
        if "W" not in t:
            continue
        a = float(t["W"]) * float(t["L"]) * float(t.get("m", t.get("mult", 1)))
        tot += a
        if f"X{m.group(1)}" in FOUR:
            four += a
    return tot, four


def screen_one(pdk_lib, name, overrides, ibias_a):
    text = candidate_netlist(overrides)
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="screen-resize-ota-"))
    ota = tmp / "ota_fd.spice"
    ota.write_text(text)
    log = run_ngspice(noise_deck(pdk_lib, ota, ibias_a))
    parsed = rn.parse_device_print(log)
    need = [f"{b}_{o}" for b, *_ in BANDS for o, _ in OUTPUTS]
    if any(n not in parsed or parsed[n]["total_V2"] is None for n in need):
        raise RuntimeError(f"{name}: no usable per-device noise breakdown\n" + log[-3000:])
    # run_noise.device_block applies the same closure gate the committed
    # device split does (sum of squares vs onoise_total^2); the full per-device
    # list is kept here rather than the 90 % coverage cut, because the floor
    # OUTSIDE the four dominant devices is what this screen is looking for.
    leaves = parse_device_mechanism(log)
    if set(leaves) != set(parsed):
        raise RuntimeError(f"{name}: per-device and per-mechanism parses disagree on the block set")
    blocks = {}
    for n in parsed:
        flick_by_dev = {}
        for (inst, mech), v in leaves[n].items():
            if mech == rn.DEV_FLICKER:
                flick_by_dev[inst] = flick_by_dev.get(inst, 0.0) + v
        blocks[n] = {**rn.device_block(parsed[n]), "devices": parsed[n]["devices"],
                     "flicker_by_device_V2": flick_by_dev}
    # The committed bench gates the in-band (flicker-dominated) blocks at
    # 1e-6. Above the band the per-device sum of squares misses the plot's own
    # total by a fraction of a percent (ngspice's per-generator decomposition
    # is not a partition of independent sources there), so those blocks are
    # gated more loosely and carry their residual instead of refusing.
    in_band = {f"{b}_{o}" for b, *_ in BANDS if b in ("grade", "baseband", "audio") for o, _ in OUTPUTS}
    def off(n):
        return max(abs(blocks[n]["closure_devices_rel"]), abs(blocks[n]["closure_mechanisms_rel"]))
    bad = [n for n in need if off(n) > (rn.DEV_CLOSURE_TOL if n in in_band else ABOVE_BAND_CLOSURE_TOL)]
    if bad:
        raise RuntimeError(f"{name}: per-device closure failed for {', '.join(bad)}; "
                           "the decomposition is not trustworthy")
    op = parse_scalars(log, "OP", OP_PARAMS)
    missing = [k for k in OP_PARAMS if k not in op]
    if missing:
        raise RuntimeError(f"{name}: operating point not read ({', '.join(missing)})\n" + log[-3000:])
    s_log = run_ngspice(settling_deck(pdk_lib, ota, ibias_a))
    settle = _parse_settling(s_log)
    area, four_area = gate_area_um2(text)
    bands = {f"{b}_{o}": band_summary(blocks[f"{b}_{o}"], b in KEEP_DEVICE_BANDS and o == "nqci")
             for b, *_ in BANDS for o, _ in OUTPUTS}
    caps = rn.drawn_caps()
    return {
        "overrides_W_L_um": {k: list(v) for k, v in overrides.items()},
        # sha256 of the netlist as handed to ngspice: the committed file with
        # its `+` continuation lines joined (base), with the overrides applied.
        "ota_netlist_sha256": sha256(ota),
        "ibias_A": ibias_a,
        "gate_area_um2": {"ota_total": area, "four_named_devices": four_area},
        "operating_point": op,
        "analog_power_W": abs(op["i_vdda_a"]) * 1.8,
        "summing_node_input_pair_gate_cap_F": abs(op["cgs_input_pair_f"]) + abs(op["cgd_input_pair_f"]),
        "settling": settle,
        "input_referral_v": 1.0 / caps["drawn_ratio_cs_over_ci"],
        "bands_nqci_V2": {b: bands[f"{b}_nqci"] for b, *_ in BANDS},
        "bands_vod_V2": {b: bands[f"{b}_vod"] for b, *_ in BANDS},
        "first_stage_estimate": project({f"{b}_nqci": bands[f"{b}_nqci"] for b, *_ in BANDS},
                                        1.0 / caps["drawn_ratio_cs_over_ci"]),
    }


def _parse_settling(log):
    """The settling bench's printed measurements, by the order they were printed."""
    vals = {}
    for raw in log.splitlines():
        m = _SCALAR.match(raw.strip())
        if m and m.group(1) in SETTLING_KEYS:
            vals[m.group(1)] = float(m.group(2))
    return {k: vals.get(k) for k in SETTLING_KEYS}


def screen(pdk_lib, names=None, biases=None):
    out = {"corner_id": CORNER, "source": "T",
           "result_kind": ("simulated (local ngspice -b, transistor-level; one corner by design: "
                           "a sizing screen, not a corner verdict). A simulated number is never "
                           "called measured."),
           "tool_sha256": sha256(__file__),
           "probe_deck_sha256": sha256(NOISE_DECK),
           "settling_deck_sha256": sha256(SETTLING_DECK),
           "committed_ota_netlist_sha256": sha256(OTA_NETLIST),
           "ngspice": ngspice_version(),
           "lines_V2": {"flicker_both_otas": FLICKER_LINE_V2, "amplifier_thermal_and_shot": AMP_THERMAL_LINE_V2},
           "bands_Hz": {b: [lo, hi] for b, lo, hi in BANDS},
           "candidates": {}}
    for name in names or candidates():
        out["candidates"][name] = {}
        for bname in biases or DEFAULT_BIASES:
            out["candidates"][name][bname] = screen_one(pdk_lib, name, candidates()[name], BIASES[bname])
        base = out["candidates"]["base"] if "base" in out["candidates"] else None
        for bname in out["candidates"][name]:
            est = out["candidates"][name][bname]["first_stage_estimate"]
            if base and name != "base" and bname in base:
                ref = base[bname]["first_stage_estimate"]
                for key in ("flicker_grade", "flicker_baseband", "thermal_inband"):
                    est[f"{key}_improvement_db"] = (10.0 * math.log10(ref[f"{key}_V2"] / est[f"{key}_V2"])
                                                    if est[f"{key}_V2"] > 0 and ref[f"{key}_V2"] > 0 else None)
        print(f"screened {name}", file=sys.stderr)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pdk-root")
    ap.add_argument("--candidate", action="append", help="screen only these (repeatable)")
    ap.add_argument("--bias", action="append", help="only these bias points (repeatable)")
    ap.add_argument("--record", action="store_true", help="write screen-<label>.json (append-only)")
    ap.add_argument("--record-name", default="screen.json")
    a = ap.parse_args()
    pin = json.load(open(REPO / "sim/pdk.json"))
    variant_root, stamp = require_pinned_pdk(pin, a.pdk_root)
    out = HERE / a.record_name
    if refuse_existing_output(a.record, out):
        return 2
    names = a.candidate or list(candidates())
    unknown = [n for n in names if n not in candidates()] + [b for b in (a.bias or []) if b not in BIASES]
    if unknown:
        print(f"REFUSE: unknown candidate or bias {', '.join(unknown)}", file=sys.stderr)
        return 2
    res = screen(variant_root / "libs.tech/ngspice/sky130.lib.spice", names, a.bias)
    res["pdk_sources_stamp"] = stamp
    res["pdk_pin"] = {"file": "sim/pdk.json", "open_pdks_revision": pin["open_pdks_revision"]}
    text = json.dumps(res, indent=2) + "\n"
    if a.record:
        out.write_text(text)
        print(f"wrote {out}", file=sys.stderr)
    else:
        print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
