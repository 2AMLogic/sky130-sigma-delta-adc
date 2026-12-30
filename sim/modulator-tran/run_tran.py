#!/usr/bin/env python3
"""Short full-modulator transient runner (simulated, transistor-level).

See README.md. Submits request.json (DR-002 anchor set, 7 points) through
`klt sim` to the batch fleet; never falls back to a local grid.

    python3 -I sim/modulator-tran/run_tran.py --probe    # 1 local corner, no record
    python3 -I sim/modulator-tran/run_tran.py            # the 7 anchors
    python3 -I sim/modulator-tran/run_tran.py --record   # write record.json + samples/

A completed run is saved under .partials/, so --record can be run later without
re-simulating. --resume always asks klt to finish the outstanding shards.
"""
import argparse
from bisect import bisect_right
import hashlib
import json
import math
import pathlib
import sys
import tempfile
from types import SimpleNamespace

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(HERE.parent))
import settling_common as sc  # noqa: E402
from chop_fixture import CHOP_MODULATOR, chopped_modulator  # noqa: E402
from settling_common import klt_version, require_pinned_stamp, run_klt, sha256  # noqa: E402

sys.path.insert(0, str(HERE))
import make_request as mk  # noqa: E402

# The bench in use: the committed 1024-clock bench (the module itself) or the
# long-record bench (mk.LONG, DR-001 corrigendum 01 / issue #290). Both expose
# the same attribute names; every bench-dependent reference below goes through
# B so the two never drift. The committed record.json / request.json /
# modulator_tran.cir / report.json / samples/ belong to the default bench and
# are never overwritten: the long bench writes its own files (issue #290,
# append-only evidence -- record.json binds its deck/request by sha256 and
# sim/bmodel/item5-model-run.json pins xcheck-record.json, so regenerating any
# of them would break a live evidence chain).
B = mk

PARTIALS = HERE / ".partials"     # gitignored
ARTIFACTS = HERE / ".artifacts"   # raw klt report / batch receipt, gitignored
# klt's own scratch (shard map, per-job receipts), gitignored under .partials.
# It is NOT a fresh mkdtemp on purpose: --resume re-launches only the shards a
# previous run left unfinished, and the shard map it reads lives here.
SCRATCH = PARTIALS / "klt-run"

# The scalar measurements carried into the per-corner summary: the scalar
# cards' names, in request order, as make_request defines them once. The
# per-clock sample cards (sb_/s1_/s2_) are read straight off the report
# instead: there are 3*N_REC of them and they belong in the samples file, not
# the summary.
KEYS = mk.KEYS

# The two independent routes to average power (a cycle-aligned time-weighted
# mean of v*i, and klt's own integration of the same source's energy over the
# same window) must agree to this relative tolerance. They are computed by
# different code on different vectors, so a disagreement means one of them is
# not measuring what the record says it measures.
POWER_ROUTE_TOL = 1e-3

NETLISTS = {
    "modulator_netlist_sha256": "design/modulator/modulator.spice",
    "ota_netlist_sha256": "design/ota/ota_fd.spice",
    "comparator_netlist_sha256": "design/modulator/comparator/comparator.spice",
}


def netlists():
    return {**NETLISTS, "modulator_netlist_sha256": getattr(B, "MODULATOR", NETLISTS["modulator_netlist_sha256"])}


def shas():
    """What a result is bound to: request, deck and the included netlists."""
    return {**sc.shas(HERE / B.REQUEST, HERE / B.DECK),
            **{k: sha256(REPO / v) for k, v in netlists().items()}}


def identity_problems(rep, pin, submitted):
    return sc.report_identity_problems(rep, {v: submitted[k] for k, v in netlists().items()},
                                       pin, deck_sha256=submitted["deck_sha256"])


def identity_matches(rep, pin, submitted):
    bad = identity_problems(rep, pin, submitted)
    if bad:
        print(f"REFUSE: report identity: {'; '.join(bad)}", file=sys.stderr)
    return not bad


def nominal_request(parent):
    """Use the parent's nominal anchor, including its swept clock supply."""
    corners = parent["corners"]
    units = [u for u in corners["units"] if sc.corner_key(u) == NOMINAL]
    if len(units) != 1 or units[0]["supply_v"] != {"vdda": 1.8, "vclk": 1.8}:
        raise ValueError(f"the parent must have one nominal unit {NOMINAL} with vclk=1.8 V")
    return {**parent, "backend": "local", "corners": {**corners, "units": units}}


def corner_slug(c):
    """Stable file name for a corner: process, Vdda, temperature.

    `m` rather than a minus sign below zero, so the name never starts a shell
    option or collides with the field separator.
    """
    t = c["temperature_c"]
    temp = f"m{abs(t):g}" if t < 0 else f"{t:g}"
    return f"{c['process']}-{c['supply_v']['vdda']:.3f}V-{temp}C"


def measurement_map(corner):
    return {m["name"]: m for m in corner["measurements"]}


# ------------------------------------------------------------ record gates --
def anchors_complete(corners, expected=len(mk.ANCHOR_POINTS)):
    """True if the report holds one entry per DR-002 anchor; else print REFUSE.

    The row count AND the identities (issue #393): the rule itself is
    `sc.anchors_complete`, and this bench's corner entries -- a report
    corner's process, supply_v and temperature_c -- convert to the hashable
    anchor identity at the boundary here. A same-count substitution of one
    anchor is not coverage.
    """
    return sc.anchors_complete([sc.corner_key(c) for c in corners.values()],
                               expected)


def scalars_present(corners):
    """True if every anchor produced every scalar measurement.

    A fleet job that dies still returns one entry per point, so a count gate
    alone lets an empty grid become a "record". A corner that merely misses a
    limit still produces values, so requiring a non-null value everywhere
    separates "simulated and failing" from "never simulated".
    """
    bad = []
    for cid, c in sorted(corners.items()):
        for k in KEYS:
            if c.get(k) is None:
                bad.append((cid, k))
    if bad:
        names = ", ".join(f"{cid}:{k}" for cid, k in bad[:8])
        print(f"REFUSE: {len(bad)} missing scalar measurement(s) ({names}"
              f"{', ...' if len(bad) > 8 else ''}); nothing was simulated "
              "there, so no record is written", file=sys.stderr)
        return False
    return True


def samples_present(samples, n_rec=None):
    """True if every anchor returned a full per-clock sample set."""
    n_rec = mk.N_REC if n_rec is None else n_rec
    bad = [(cid, len(s["bs_v"]), len(s["o1d_v"]), len(s["o2d_v"]))
           for cid, s in sorted(samples.items())
           if not (len(s["bs_v"]) == len(s["o1d_v"]) == len(s["o2d_v"]) == n_rec)]
    if bad:
        print(f"REFUSE: {len(bad)} anchor(s) returned an incomplete per-clock "
              f"sample set (want {n_rec} of each): {bad[:4]}; no record written",
              file=sys.stderr)
        return False
    return True


def clock_ran_at_fs(corners, n_rec=None):
    """True if phi1 rose exactly once per recorded clock at every anchor.

    This is the row 5 admission gate, not a limit restatement: a record whose
    clock generator did not run for the whole window is not a record of
    N_REC modulator clocks whatever else it measured.
    """
    n_rec = mk.N_REC if n_rec is None else n_rec
    bad = {cid: c["phi1_edges"] for cid, c in sorted(corners.items())
           if c["phi1_edges"] != n_rec}
    if bad:
        print(f"REFUSE: phi1 did not rise exactly {n_rec} times in the record "
              f"window at {bad}; the loop was not clocked at fs for the whole "
              "record, so no record is written", file=sys.stderr)
        return False
    return True


def power_routes_agree(corners, window_s, tol=POWER_ROUTE_TOL):
    """True if the cycle-mean and energy-integral routes to P(VDDA) agree."""
    bad = {}
    for cid, c in sorted(corners.items()):
        from_energy = c["e_vdda"] / window_s
        ref = max(abs(c["p_vdda"]), 1e-12)
        rel = abs(from_energy - c["p_vdda"]) / ref
        if rel > tol:
            bad[cid] = {"p_vdda_cycle_mean_W": c["p_vdda"],
                        "p_vdda_from_energy_W": from_energy, "rel": rel}
    if bad:
        print(f"REFUSE: the cycle-mean and energy routes to the VDDA power "
              f"disagree by more than {tol:g} at {json.dumps(bad, indent=2)}; "
              "no record written", file=sys.stderr)
        return False
    return True


# ------------------------------------------------------------- extraction --
def chop_transitions(measurements):
    """Require one polarity enable in every recorded phi1 interval, alternating."""
    def rises(name):
        result = measurements.get(name, {}).get("crossings") or {}
        return [] if result.get("truncated") else result.get("times") or []

    clock = rises("phi1_edges")
    pos, neg = rises("chop_pos_edges"), rises("chop_neg_edges")
    events = sorted([(t, "pos") for t in pos] + [(t, "neg") for t in neg])
    complete = len(clock) == B.N_REC and all(math.isfinite(t) for t in clock)
    complete = complete and all(b > a for a, b in zip(clock, clock[1:]))
    by_cycle = [[] for _ in clock]
    outside, repeated = [], []
    previous = None
    for t, phase in events:
        i = bisect_right(clock, t) - 1
        if not complete or i < 0 or t >= clock[-1] + B.TPER:
            outside.append(t)
            continue
        by_cycle[i].append(t - clock[i])
        if phase == previous:
            repeated.append(i)
        previous = phase
    empty = [i for i, times in enumerate(by_cycle) if not times]
    multiple = [i for i, times in enumerate(by_cycle) if len(times) > 1]
    valid = (complete and len(pos) == len(neg) == B.N_REC // 2
             and not (outside or repeated or empty or multiple))
    delays = [times[0] for times in by_cycle if times]
    return {"positive_rises": len(pos), "negative_rises": len(neg),
            "alternates_each_clock": valid, "complete_phi1_clock": complete,
            "empty_phi1_intervals": empty, "multiple_rise_intervals": multiple,
            "repeated_polarity_intervals": repeated, "out_of_window_rises": len(outside),
            "delay_after_phi1_rise_s": [min(delays), max(delays)] if valid else None}


def extract(rep, rec_clocks=None):
    """(summary corners, per-clock samples) from a klt sim report."""
    rec_clocks = mk.REC_CLOCKS if rec_clocks is None else rec_clocks
    corners, samples = {}, {}
    for c in rep["corners"]:
        m = measurement_map(c)
        cid = c["corner_id"]
        entry = {"status": c["status"],
                 "process": c["process"], "supply_v": c["supply_v"],
                 "temperature_c": c["temperature_c"],
                 "slug": corner_slug(c),
                 # Kept because the record's record-length justification is a
                 # cost argument: this is what the run actually cost, beside
                 # the estimate that chose the length.
                 "runtime_s": c.get("runtime_s"),
                 "peak_rss_bytes": c.get("peak_rss_bytes"),
                 **{k: m.get(k, {}).get("value") for k in KEYS},
                 "measurement_status": {k: m.get(k, {}).get("status") for k in KEYS},
                 "diagnostics": sorted({d["code"] for d in c.get("diagnostics", [])})}
        bs_times = (m.get("bs_edges", {}).get("crossings") or {})
        entry["bs_edge_times_s"] = bs_times.get("times")
        entry["bs_edge_kinds"] = bs_times.get("edges")
        entry["bs_edges_truncated"] = bs_times.get("truncated")
        if getattr(B, "MODULATOR", None) == CHOP_MODULATOR:
            entry["chop_clock"] = chop_transitions(m)
        corners[cid] = entry
        samples[cid] = per_clock(m, cid, c, rec_clocks)
    return corners, samples


def per_clock(m, cid, corner, rec_clocks):
    """The committed per-clock sample set for one anchor."""
    t, u, bs_v, o1, o2 = [], [], [], [], []
    for k in rec_clocks:
        sb = m.get(f"sb_{k:05d}", {}).get("value")
        s1 = m.get(f"s1_{k:05d}", {}).get("value")
        s2 = m.get(f"s2_{k:05d}", {}).get("value")
        if sb is None or s1 is None or s2 is None:
            continue
        t.append(B.sample_time(k))
        u.append(B.u_diff(B.sample_time(k)))
        bs_v.append(sb)
        o1.append(s1)
        o2.append(s2)
    vdda = corner["supply_v"]["vdda"]
    return {
        "corner_id": cid,
        "process": corner["process"],
        "vdda_v": vdda,
        "temperature_c": corner["temperature_c"],
        "result_kind": "simulated (ngspice, transistor-level); never measured",
        "first_clock_index": rec_clocks[0],
        "n_clocks": len(t),
        "t_s": [round(x, 13) for x in t],
        "u_diff_v": [round(x, 9) for x in u],
        "bs_v": [round(x, 7) for x in bs_v],
        "y": [1 if x > 0.5 * vdda else -1 for x in bs_v],
        "o1d_v": [round(x, 7) for x in o1],
        "o2d_v": [round(x, 7) for x in o2],
    }


def input_sequence_block():
    """Everything a sibling needs to rebuild the discrete input u[n]."""
    return {
        "tone_hz": B.FIN_HZ,
        "tone_cycles_in_record": B.CYCLES,
        "amplitude_dbfs": B.AMP_DBFS,
        "amplitude_peak_per_side_V": B.AMP_SE_V,
        "amplitude_peak_differential_V": 2 * B.AMP_SE_V,
        "full_scale_differential_V": B.VREF_DIFF_V,
        "full_scale_note": (
            "Model B's full scale is the 1.2 V differential reference "
            "(sim/bmodel/model.py); -6 dBFS is 0.6 V peak differential, which "
            "is spec row 11's 0.5*VREF and the operating point spec sec 5.4 "
            "derives the swing from."),
        "phase_rad_at_t0": 0.0,
        "waveform": ("u(t) = 2*amplitude_peak_per_side_V * "
                     "sin(2*pi*tone_hz*t), differential, t in seconds from the "
                     "start of the transient; vinp = 0.9 + A*sin, "
                     "vinn = 0.9 - A*sin"),
        "fs_hz": B.FS_HZ,
        "clock_source": (f"Vclk PULSE, first rising 50 % crossing at "
                         f"{B.TRISE0:.12g} s, period {B.TPER:.12g} s, 50 % "
                         f"duty, 0.2 ns edges, rescaled per corner to that "
                         f"corner's Vdda (corners.supply_waveforms)"),
        "input_sampling_edge": (
            "The input is sampled by the integrator cell during phi1, bottom "
            "plate first: phi1e falls before phi1 (design/modulator/README.md). "
            "phi1 is high while clk is low, so clock k samples the input "
            "around t = TRISE0 + (k + 0.5 .. 1.0)*Tclk; the exact instant is "
            "clkgen's phi1e falling edge and is corner dependent. u[n] in the "
            "samples files is the continuous-time differential input evaluated "
            "at the sample instant below, not at phi1e's fall: it is the "
            "analytic tone, so a sibling that wants another instant computes "
            "it from `waveform` directly."),
        "sample_instant": (
            "Each committed per-clock value is a .meas FIND of the held node "
            "at t = TRISE0 + (k + 0.5)*Tclk, clock k's falling 50 % crossing "
            "of the clk source. That is the end of the phi2 integrate phase "
            "and a few hundred ps before clkgen lowers phi2, so both "
            "integrator outputs carry the charge that clock transferred and "
            "are still driven."),
        "bitstream_polarity": (
            "bs high = the comparator decided y = +1 (bs and dp are both "
            "buffered from the latch node q; design/modulator/README.md). "
            "`y` in the samples files is +1 where bs_v > Vdda/2."),
    }


def staged_request_hashes(tag):
    """klt's own sha256 of the request document it staged, per batch job.

    The record names these because they are what binds it to the bytes the
    fleet actually ran. `environment.netlist_sha256` does not: klt computes it
    client-side when it assembles the report, so a netlist edited between
    submission and collection is hashed there as though it had been
    simulated (2AMLogic/klayout-tools#5569). A job receipt, by contrast, is
    written at launch and records what was uploaded.

    The shard map's `fingerprint` would do the same job, but klt removes the
    map once every shard is collected -- there is nothing left to resume --
    so it is gone by the time a record is written. The receipts persist.

    Returns the distinct values in first-seen order: one submission stages
    once, and a `--resume` of an unchanged request stages the same bytes, so
    a single value is the expected result and more than one is a signal.
    """
    out = []
    for f in sorted((SCRATCH / f"out-{tag}").glob("batch-receipt-*.json")):
        try:
            h = json.loads(f.read_text()).get("request_sha256")
        except (OSError, ValueError):
            continue
        if h and h not in out:
            out.append(h)
    return out


def batch_job_ids(rep_env):
    """The fleet job id(s) behind this report.

    A one-unit-per-job split reports `environment.remote` as a `fleet[]` array
    with a `job_ids` roll-up instead of a single `job_id`, so both shapes are
    read here; the record names whichever the run produced.
    """
    remote = rep_env.get("remote") or {}
    ids = remote.get("job_ids")
    if ids:
        return list(ids)
    if remote.get("fleet"):
        return [f["job_id"] for f in remote["fleet"] if f and f.get("job_id")]
    return [remote["job_id"]] if remote.get("job_id") else []


def build_record(results, stamp, pin, rep_env, window_s, provenance=None, *, identity=None):
    corners = results["corners"]
    worst_p = max((c["p_ana"], cid) for cid, c in corners.items())
    worst_o1 = max((c["o1_swing_pp"], cid) for cid, c in corners.items())
    worst_o2 = max((c["o2_swing_pp"], cid) for cid, c in corners.items())
    bin_bw = B.FS_HZ / B.N_REC
    return {
        "fixture": B.RECORD_FIXTURE,
        "result_kind": (
            "simulated (ngspice, transistor-level netlists of the assembled "
            "modulator; not the behavioural model, not measured silicon)"),
        "evidence_source": B.RECORD_EVIDENCE_SOURCE,
        "record_length": {
            "modulator_clocks": B.N_REC,
            "settling_clocks_discarded": B.N_SETTLE,
            "output_samples_at_osr_128": B.N_REC / 128,
            "window_s": window_s,
            "transient_end_s": mk.window(B.N_REC)[3],
            "max_timestep_s": B.T_MAX_STEP,
            "chosen_because": B.RECORD_LENGTH_NOTE,
        },
        "sndr": {
            "computed": False,
            "why_not": B.RECORD_SONDR_NOTE.format(
                n_rec=B.N_REC, bin_bw=bin_bw, n_out=B.N_REC / 128),
        },
        "corner_set": {
            "name": "DR-002 anchor set",
            "points": len(B.ANCHOR_POINTS),
            "subset_statement": (
                "A declared subset of the DR-002 full 45-point grid: DR-002 "
                "names the anchor set for the expensive runs and lists the "
                "full-modulator transient as one of them. This record "
                "is an anchor-subset result and is not a full-grid result."),
            "anchors": [{"process": p, "vdda_v": v, "temperature_c": t}
                        for p, v, t in B.ANCHOR_POINTS],
        },
        "limits": {
            "p_ana_max_W": B.P_ANA_MAX_W,
            "p_ana_source": "spec/modulator-adc.md row 13 (P_ana <= 1 mW)",
            "p_ana_definition": (
                "Time-weighted mean over the recorded clocks of the power "
                "delivered by the VDDA source plus the two reference sources. "
                f"The {B.IBIAS_UA} uA bias current is drawn from vdda, so it is inside the "
                "VDDA term. The vcm source is reported as p_vcm and is NOT in "
                "this sum."),
            "swing_max_Vpp": B.SWING_MAX_VPP,
            "swing_source": (
                "spec/modulator-adc.md sec 5.4: the integrator outputs 'stay "
                "well inside the ~1.39 Vpp output swing sky130-opamp reports "
                "at its worst corner'. That sentence is the only swing figure "
                "the ratified spec gives and no new number is introduced "
                "here. It is applied to the DIFFERENTIAL integrator output, "
                "which is how design/ota/SIZING.md 'Swing vs spec 5.4' reads "
                "it (it compares ~2.3 Vpp differential of static headroom "
                "against it). The single-ended extremes are reported beside "
                "it, ungraded, so the other reading of the sentence stays "
                "visible. It is the CONTINUOUS-TIME extreme over the window, "
                "which is what the amplifier has to deliver; the per-clock "
                "samples in samples/ are the held states and have a smaller "
                "peak-to-peak, because they skip the switching transients "
                "between sample instants. The two are not in conflict and "
                "neither replaces the other."),
            "row_12_coverage": (
                "Row 12 (supply 1.62-1.98 V) is covered by the anchor set "
                "spanning 1.620, 1.800 and 1.980 V, not by a limit of its "
                "own."),
        },
        "boundary": {
            "vcm_V": 0.9, "vrefp_V": 1.5, "vrefn_V": 0.3,
            "vref_differential_V": mk.VREF_DIFF_V, "ibias_uA": B.IBIAS_UA,
            "note": ("DR-005: the reference, vcm and bias are ideal inputs at "
                     "the boundary. vcm is held at 0.9 V on every corner and "
                     "does not track Vdda, as in the other transistor-level "
                     "benches here."),
        },
        "input_sequence": input_sequence_block(),
        "pdk_sources_stamp": stamp,
        "pdk_pin": {"file": "sim/pdk.json",
                    "open_pdks_revision": pin["open_pdks_revision"]},
        # The klt that RAN the corners, from the report's own provenance --
        # not `klt --version` at record time. This is a shared host whose tool
        # is re-provisioned under running work, so the two can differ, and the
        # record has to name the one that produced the numbers.
        "klt": klt_version(provenance),
        "klt_git_commit": (provenance or {}).get("klt_git_commit"),
        "batch_staged_request_sha256": results.get("staged_request_sha256"),
        "ngspice": rep_env.get("engine_version", "unknown"),
        "engine_host": rep_env.get("engine_host"),
        "remote": rep_env.get("remote"),
        "batch_job_ids": batch_job_ids(rep_env),
        **(identity if identity is not None else shas()),
        "samples": results["samples_index"],
        "corners": corners,
        "summary": {
            "corner_count": len(corners),
            "pass": sum(1 for c in corners.values() if c["status"] == "pass"),
            "fail": sum(1 for c in corners.values() if c["status"] != "pass"),
            "worst_p_ana_W": {"value": worst_p[0], "corner": worst_p[1]},
            "worst_o1_swing_pp_V": {"value": worst_o1[0], "corner": worst_o1[1]},
            "worst_o2_swing_pp_V": {"value": worst_o2[0], "corner": worst_o2[1]},
            "slowest_corner_runtime_s": max(
                ((c.get("runtime_s") or 0.0), cid) for cid, c in corners.items()),
        },
        "pass": all(c["status"] == "pass" for c in corners.values()),
    }


# ------------------------------------------------------------------- main --
def dump_samples(s):
    """JSON with the per-clock arrays on one line each.

    `indent` would put one number per line and multiply the file size by
    about five, for a file nothing reads by eye.
    """
    arrays = {k: v for k, v in s.items() if isinstance(v, list)}
    stub = {k: (f"@@{k}@@" if k in arrays else v) for k, v in s.items()}
    text = json.dumps(stub, indent=1)
    for k, v in arrays.items():
        text = text.replace(f'"@@{k}@@"', json.dumps(v, separators=(",", ":")))
    return text + "\n"


def write_samples(samples, outdir):
    outdir.mkdir(parents=True, exist_ok=False)
    index = {}
    for cid, s in sorted(samples.items()):
        name = f"{corner_slug(s_corner(s))}.json"
        path = outdir / name
        path.write_text(dump_samples(s))
        # Paths are relative to the record's directory. Each run owns its
        # sample directory for as long as the record indexes those bytes.
        index[cid] = {"file": f"{outdir.name}/{name}", "sha256": sha256(path),
                      "n_clocks": s["n_clocks"]}
    return index


def s_corner(s):
    return {"process": s["process"], "supply_v": {"vdda": s["vdda_v"]},
            "temperature_c": s["temperature_c"]}


NOMINAL = ("tt", 1.8, 27)


def bench_limits():
    return {m["name"]: m["limits"] for m in mk.scalar_measurements(B.N_REC) if "limits" in m}


def limits_match(measurements, *, source):
    """The requested and reported limits must be exactly the bench limits."""
    limited = [m for m in measurements if m.get("limits") is not None]
    actual = {m["name"]: m["limits"] for m in limited}
    expected = bench_limits()
    if actual != expected or len(limited) != len(expected):
        print(f"REFUSE: {source} measurement limits differ from the bench limits",
              file=sys.stderr)
        return False
    return True


def grades_match(corners):
    """Validate each corner's limited measurements using their finite values."""
    expected = bench_limits()
    for cid, corner in corners.items():
        for name, limits in expected.items():
            value = corner.get(name)
            if value is None or not math.isfinite(value):
                print(f"REFUSE: {cid}: no finite value for {name}", file=sys.stderr)
                return False
            passed = limits.get("min", -math.inf) <= value <= limits.get("max", math.inf)
            if corner.get("measurement_status", {}).get(name) != ("pass" if passed else "fail") or (
                corner["status"] == "pass" and not passed
            ):
                print(f"REFUSE: {cid}: {name} grade conflicts with its value and limits",
                      file=sys.stderr)
                return False
    return True


def scalar_sample_gates(corners, samples, measurements, window_s):
    """Check the native conversion clocks, samples, limits, grades and power routes."""
    if samples.keys() != corners.keys():
        print("REFUSE: sample and scalar corner identities differ", file=sys.stderr)
        return False
    for cid, sample in samples.items():
        if (sample.get("corner_id") != cid
                or sc.corner_key(s_corner(sample)) != sc.corner_key(corners[cid])
                or sample.get("n_clocks") != B.N_REC):
            print(f"REFUSE: {cid}: samples do not belong to this corner or record length",
                  file=sys.stderr)
            return False
    return (limits_match(measurements, source="report")
            and scalars_present(corners) and grades_match(corners)
            and samples_present(samples, n_rec=B.N_REC)
            and clock_ran_at_fs(corners, n_rec=B.N_REC)
            and power_routes_agree(corners, window_s))


def record_gates(corners, samples, measurements, window_s):
    """Admit only complete native records with a valid clock for the circuit."""
    if not scalar_sample_gates(corners, samples, measurements, window_s):
        return False
    if getattr(B, "MODULATOR", None) == CHOP_MODULATOR:
        if not all(c.get("chop_clock", {}).get("alternates_each_clock") for c in corners.values()):
            print("REFUSE: first-stage chopper did not alternate once per recorded clock", file=sys.stderr)
            return False
    return True


def anchor_units_complete(units):
    """Check the anchor identities and the clock supply swept with VDDA."""
    if not sc.anchors_complete([sc.corner_key(c) for c in units]):
        return False
    if any(c["supply_v"] != {"vdda": c["supply_v"]["vdda"], "vclk": c["supply_v"]["vdda"]}
           for c in units):
        print("REFUSE: vclk must match vdda at every anchor", file=sys.stderr)
        return False
    return True


def output_available(out, sdir):
    if out.exists() or sdir.exists():
        print(f"REFUSE: {out.name} or {sdir.name}/ exists; records and samples are append-only "
              "(use --record-name)", file=sys.stderr)
        return False
    return True


def output_paths(record_name, probe):
    default_record = B.RECORD_NAME.replace(".json", "-tt.json") if probe else B.RECORD_NAME
    default_samples = f"{B.SAMPLES_DIR}-tt" if probe else B.SAMPLES_DIR
    out = HERE / (record_name or default_record)
    sdir = out.with_name(default_samples if out.name == default_record else f"samples-{out.stem}")
    return out, sdir


def run_nominal(pin, pdk_root, submitted, out=None, sdir=None):
    """Run one local corner and retain the submitted request with its report."""
    if out is not None and not output_available(out, sdir):
        return 2
    request_path = HERE / B.REQUEST
    parent = request_path.read_bytes()
    if hashlib.sha256(parent).hexdigest() != submitted["request_sha256"]:
        print("REFUSE: the parent request changed before the nominal run", file=sys.stderr)
        return 1
    try:
        request = nominal_request(json.loads(parent))
    except ValueError as e:
        print(f"REFUSE: {e}", file=sys.stderr)
        return 1
    if timeout := getattr(B, "PROBE_TIMEOUT_S", None):
        request["options"]["timeout_s"] = timeout
    if not limits_match(request["measurements"], source="nominal request"):
        return 1
    probe_text = json.dumps(request)
    tag = f"{B.TAG}-tt"
    artifacts = None
    if out is not None:
        ARTIFACTS.mkdir(exist_ok=True)
        artifacts = pathlib.Path(tempfile.mkdtemp(prefix=f"{tag}-", dir=ARTIFACTS))
    with tempfile.TemporaryDirectory(prefix="modulator-tran-probe-") as tmp:
        res = run_klt(request_path, True, tmp, tag, None, keys=KEYS, artifacts_dir=artifacts,
                      probe_text=probe_text, pdk_root=pdk_root)
    if res is None:
        print("REFUSE: no usable nominal report", file=sys.stderr)
        return 1
    rep, _ = res
    if shas() != submitted:
        print("REFUSE: the circuit, deck or request changed during the nominal run", file=sys.stderr)
        return 1
    if not identity_matches(rep, pin, submitted):
        return 1
    fields = ("process", "supply_v", "temperature_c")
    ids = [{k: c.get(k) for k in fields} for c in rep["corners"]]
    if ids != request["corners"]["units"]:
        print(f"REFUSE: want exactly the nominal unit {request['corners']['units']}, got {ids}",
              file=sys.stderr)
        return 1
    corners, samples = extract(rep, rec_clocks=B.REC_CLOCKS)
    window_s = B.N_REC * B.TPER
    if not record_gates(corners, samples, rep.get("measurements", []), window_s):
        return 1
    if out is None:
        cid = next(iter(corners))
        print(json.dumps({"corner": corners[cid],
                          "first_8_clocks": {k: samples[cid][k][:8]
                                             for k in ("bs_v", "y", "o1d_v", "o2d_v")}},
                         indent=2))
        return 0
    request_artifact = artifacts / f"request-{tag}.json"
    report_artifact = artifacts / f"report-{tag}.json"
    executed_sha = hashlib.sha256(probe_text.encode()).hexdigest()
    try:
        report_bytes = report_artifact.read_bytes()
        artifacts_match = sha256(request_artifact) == executed_sha and json.loads(report_bytes) == rep
    except (OSError, ValueError):
        artifacts_match = False
    if not artifacts_match:
        print("REFUSE: the captured request and report do not match the nominal run",
              file=sys.stderr)
        return 1
    report_sha = hashlib.sha256(report_bytes).hexdigest()
    index = write_samples(samples, sdir)
    rec = build_record({"corners": corners, "samples_index": index}, pin["sources_stamp"], pin,
                       rep["environment"], window_s, rep["provenance"], identity=submitted)
    rec["corner_set"] = {
        "name": "nominal only", "points": 1,
        "subset_statement": (
            "tt/1.800V/27C only, run locally as a single corner. It is NOT the DR-002 "
            "anchor set and grades no other process, supply or temperature."),
        "anchors": [{"process": "tt", "vdda_v": 1.8, "temperature_c": 27}],
    }
    rec["limits"]["row_12_coverage"] = "Row 12 is not covered: one supply only."
    rec["grid_request_sha256"] = rec.pop("request_sha256")
    rec["executed_request_sha256"] = executed_sha
    rec["report_sha256"] = report_sha
    with out.open("x") as f:
        f.write(json.dumps(rec, indent=2) + "\n")
    print(f"wrote {out.name} and {sdir.name}/: pass={rec['pass']}")
    return 0 if rec["pass"] else 1


def main():
    global B
    ap = argparse.ArgumentParser()
    ap.add_argument("--pdk-root")
    ap.add_argument("--probe-timeout-s", type=int, help="wall-clock allowance for a local matched chopper or short reference probe")
    ap.add_argument("--chopped-int1", action="store_true",
                    help="run the #533 assembled first-stage candidate, at 10 uA shared bias")
    ap.add_argument("--probe", action="store_true",
                    help="one tt/27C/1.8V corner, run locally; add --long --record to save it")
    ap.add_argument("--long", action="store_true",
                    help="the long-record bench (DR-001 corrigendum 01, issue "
                         "#290): request_long.json, %d recorded clocks, "
                         "samples-long/, record-long.json -- the committed "
                         "1024-clock bench files are not touched" % mk.N_REC_LONG)
    ap.add_argument("--resume", action="store_true",
                    help="re-launch only the anchors a previous run left "
                         "unfinished (a shard the fleet refused for capacity "
                         "comes back `lost_shard`), instead of re-simulating "
                         "the whole anchor set")
    ap.add_argument("--record", action="store_true",
                    help="write the record (refuses to overwrite: records are append-only)")
    ap.add_argument("--record-name", default=None,
                    help="record file name override (default: the bench's "
                         "own -- record.json, or record-long.json with --long)")
    ap.add_argument("--ibias-total-ua", type=int, choices=(mk.IBIAS_UA, mk.IBIAS_NEW_UA),
                    default=None,
                    help="shared bias current; %d (DR-005 corrigendum 02) uses a separate "
                         "request, samples and record" % mk.IBIAS_NEW_UA)
    a = ap.parse_args()
    if a.chopped_int1 and a.ibias_total_ua not in (None, mk.IBIAS_NEW_UA):
        ap.error("--chopped-int1 uses the 10 uA shared operating point")
    if a.ibias_total_ua is None:
        a.ibias_total_ua = mk.IBIAS_NEW_UA if a.chopped_int1 else mk.IBIAS_UA
    staged = a.chopped_int1 or (not a.long and a.ibias_total_ua == mk.IBIAS_NEW_UA)
    if a.probe_timeout_s is not None and not (staged and a.probe and a.probe_timeout_s > 0):
        ap.error("--probe-timeout-s needs a positive duration and a local candidate or short 10 uA reference")
    if a.probe and a.record and not (a.long or staged):
        ap.error("--probe --record requires --long, --chopped-int1 or the short 10 uA reference")
    if staged:
        # Sibling directories preserve the design includes. Concurrent
        # reference/candidate probes have independent files and identities.
        with tempfile.TemporaryDirectory(dir=HERE.parent, prefix=".modulator-tran-") as tmp:
            B = staged_bench(pathlib.Path(tmp), a.long, a.chopped_int1)
            B.PROBE_TIMEOUT_S = a.probe_timeout_s
            return run(a)
    B = mk.LONG if a.long else mk
    if a.long and a.ibias_total_ua == mk.IBIAS_NEW_UA:
        B = mk.LONG_IB10
    return run(a)


def staged_bench(directory, long, chopped):
    bench = mk.LONG_IB10 if long else mk
    config = {key: getattr(bench, key) for key in vars(mk.LONG)}
    label = "long" if long else "short"
    circuit = "chopped" if chopped else "reference"
    tag = f"{label}-{circuit}-ib10u"
    original = NETLISTS["modulator_netlist_sha256"]
    path = CHOP_MODULATOR if chopped else original
    deck = mk.build_deck(long=long, ibias_ua=mk.IBIAS_NEW_UA)
    if chopped:
        deck = chopped_modulator(deck)
    deck_path = directory / f"modulator_tran_{tag}.cir"
    deck_path.write_text(deck)
    request = json.loads((HERE / bench.REQUEST).read_text())
    request["netlist"] = deck_path.name
    start, _, stop, _ = mk.window(bench.N_REC)
    for phase in (("pos", "neg") if chopped else ()):
        node = f"v(xmod.xi1.xota.{phase})"
        request["options"]["save_vectors"].append(node)
        request["measurements"].append(mk.crossings(f"chop_{phase}_edges", f"{node}-0.5*v(vdda)", "rise",
                                                    t_rec_from=start, t_rec1=stop))
    request_path = directory / f"request_{tag}.json"
    request_path.write_text(json.dumps(request, indent=2) + "\n")
    description = "chopper candidate" if chopped else "reference circuit"
    config.update(DECK=deck_path, REQUEST=request_path, TAG=f"anchors-{tag}",
                  RECORD_NAME=f"record-{tag}.json", SAMPLES_DIR=f"samples-{tag}",
                  MODULATOR=path, IBIAS_UA=mk.IBIAS_NEW_UA,
                  RECORD_FIXTURE=f"{bench.RECORD_FIXTURE.replace(original, path)} "
                                 f"First-stage {description} (#533), 10 uA shared.")
    return SimpleNamespace(**config)


def run(a):
    pin = json.loads((REPO / "sim/pdk.json").read_text())
    root, stamp = require_pinned_stamp(pin, a.pdk_root)
    submitted = shas()
    if a.probe:
        if not a.record:
            return run_nominal(pin, root, submitted)
        out, sdir = output_paths(a.record_name, probe=True)
        return run_nominal(pin, root, submitted, out, sdir)

    out, sdir = output_paths(a.record_name, probe=False)
    if a.record and not output_available(out, sdir):
        return 2

    parent = (HERE / B.REQUEST).read_bytes()
    if hashlib.sha256(parent).hexdigest() != submitted["request_sha256"]:
        print("REFUSE: the anchor request changed before the run", file=sys.stderr)
        return 1
    request = json.loads(parent)
    if not (anchor_units_complete(request["corners"]["units"])
            and limits_match(request["measurements"], source="anchor request")):
        return 1

    submitted["pdk_sources_stamp"] = stamp
    saved = None
    if a.record and not a.resume:
        saved = sc.load_partial(PARTIALS / f"{B.TAG}.json", submitted)

    fresh = saved is None
    if fresh:
        SCRATCH.mkdir(parents=True, exist_ok=True)
        res = run_klt(HERE / B.REQUEST, False, SCRATCH, B.TAG, None, keys=KEYS,
                      artifacts_dir=ARTIFACTS, resume=a.resume)
        if res is None:
            print(f"REFUSE: no usable report (see .artifacts/klt-{B.TAG}.stderr.txt); "
                  "not falling back to a local grid or to .partials/",
                  file=sys.stderr)
            return 1
        rep, _ = res
        if {**shas(), "pdk_sources_stamp": stamp} != submitted:
            print("REFUSE: the circuit, deck or request changed during the transient run",
                  file=sys.stderr)
            return 1
        if not (identity_matches(rep, pin, submitted)
                and anchor_units_complete(rep["corners"])
                and limits_match(rep.get("measurements", []), source="report")):
            return 1
        corners, samples = extract(rep, rec_clocks=B.REC_CLOCKS)
        if len(corners) != len(rep["corners"]):
            print("REFUSE: duplicate report corner IDs", file=sys.stderr)
            return 1
        saved = {"corners": corners, "samples": samples,
                 "environment": rep.get("environment", {}),
                 "provenance": rep.get("provenance", {}),
                 "staged_request_sha256": staged_request_hashes(B.TAG),
                 "measurement_rollup": [m for m in rep.get("measurements", [])
                                        if m["name"] in KEYS],
                 **submitted}
    elif not identity_matches(saved, pin, submitted):
        return 1
    corners, samples = saved["corners"], saved["samples"]
    window_s = B.N_REC * B.TPER
    if not (anchor_units_complete(list(corners.values()))
            and record_gates(corners, samples, saved.get("measurement_rollup", []), window_s)):
        return 1
    if fresh:
        sc.save_partial(PARTIALS / f"{B.TAG}.json", saved)
    print(json.dumps({cid: {"status": c["status"], "p_ana_W": c["p_ana"],
                            "o1_swing_pp_V": c["o1_swing_pp"],
                            "o2_swing_pp_V": c["o2_swing_pp"],
                            "phi1_edges": c["phi1_edges"],
                            "bs_edges": c["bs_edges"]}
                      for cid, c in sorted(corners.items())}, indent=2))
    if not a.record:
        print(f"all {len(B.ANCHOR_POINTS)} anchors complete; "
              "re-run with --record to write the record")
        return 0

    index = write_samples(samples, sdir)
    rec = build_record({"corners": corners, "samples_index": index,
                        "staged_request_sha256":
                            saved.get("staged_request_sha256")
                            or staged_request_hashes(B.TAG)},
                       stamp, pin, saved["environment"], window_s,
                       saved.get("provenance"), identity=submitted)
    rec["measurement_rollup"] = saved.get("measurement_rollup", [])
    if "submit_override" in saved["environment"]:
        rec["submit_override"] = saved["environment"]["submit_override"]
    with out.open("x") as f:
        f.write(json.dumps(rec, indent=2) + "\n")
    print(f"wrote {out.name} and {sdir.name}/: pass={rec['pass']} "
          f"({rec['summary']['pass']}/{rec['summary']['corner_count']} anchors)")
    return 0 if rec["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
