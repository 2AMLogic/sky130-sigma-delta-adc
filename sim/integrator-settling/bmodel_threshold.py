#!/usr/bin/env python3
"""Largest B-model `settling_error` that still keeps peak SNDR >= 80 dB.

The transistor-level grid in record.json gives a settling error per PVT point;
this gives the budget to compare it against. Behavioural model B
(`sim/bmodel/model.py`) applies `settling_error` as a gain factor
`(1 - settling_error)` on both integrator inputs, so this extracts the
*linear* tolerance only -- see the limitation note in README.md.

    python3 -I sim/integrator-settling/bmodel_threshold.py --out /tmp/settling.json
    # Add --records to append the two bracketing sweeps to sim/bmodel/records/.

The sweep includes the exact row-11 half-scale endpoint. Earlier scans used
the diagnostic -6 dBFS endpoint. All summaries are exclusive-create.
"""
import argparse, datetime, math, pathlib, sys

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parents[1]
BMODEL = REPO / "sim/bmodel"
sys.path.insert(0, str(BMODEL))

import numpy as np  # noqa: E402
import model  # noqa: E402
import run as bmodel_run  # noqa: E402

TARGET_DB = 80.0      # spec: 80 dB in 20 kHz (CLAUDE.md); 70 dB fallback, 90 dB stretch
N_OUT = 2 ** 16       # >= 2^16 for evidence (CLAUDE.md record-length rule)
COARSE = [0.0, 0.1, 0.2, 0.3, 0.4, 0.45, 0.5, 0.55, 0.6, 0.65, 0.7]
STEP = 0.01           # resolution the threshold is quoted to
HALF_SCALE_DBFS = 20 * math.log10(0.5)
AMPLITUDES_DBFS = [a for a in bmodel_run.AMPLITUDES_DBFS if a < HALF_SCALE_DBFS] + [HALF_SCALE_DBFS]
OUT_NAME = "bmodel-threshold-half-scale.json"


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--records", action="store_true",
                    help="also append both bracket records to sim/bmodel/records/")
    ap.add_argument("--record-len", type=int, default=N_OUT)
    ap.add_argument("--out", type=pathlib.Path, default=HERE / OUT_NAME,
                    help="fresh path for the summary (existing files are protected)")
    a = ap.parse_args(argv)
    if a.out.exists():
        ap.error(f"refusing to overwrite {a.out}. Use --out with a fresh path.")
    if a.record_len < 1 or a.record_len & (a.record_len - 1):
        ap.error("--record-len must be a positive power of two")

    sweeps = {}

    def measure(se):
        params = dict(model.PARAM_DEFAULTS, settling_error=se)
        sweeps[se] = bmodel_run.sweep(params, a.record_len, AMPLITUDES_DBFS)
        best = sweeps[se][1]
        print(f"  settling_error={se:<5g} peak {best['sndr_db']:6.2f} dB @ {best['amplitude_dbfs']} dBFS")
        return best["sndr_db"] >= TARGET_DB

    passed = [se for se in COARSE if measure(se)]
    if not passed:
        sys.exit(f"REFUSE: no scanned settling_error meets {TARGET_DB} dB")
    lo = max(passed)
    if lo == max(COARSE):
        sys.exit(f"REFUSE: highest coarse point meets {TARGET_DB} dB; widen COARSE")
    hi = min(se for se in COARSE if se > lo)
    print(f"  refining on the {STEP} grid in [{lo}, {hi}]")
    threshold = lo
    for i in range(1, round((hi - lo) / STEP)):
        se = round(lo + i * STEP, 4)
        if measure(se):
            threshold = se
    first_fail = min(se for se in sweeps if se > threshold)
    _, thr_best, det, cycles = sweeps[threshold]
    scan = [{"settling_error": se, "peak_sndr_db": best["sndr_db"],
             "amplitude_dbfs": best["amplitude_dbfs"]}
            for se, (_, best, _, _) in sorted(sweeps.items())]
    out = {
        "question": f"largest B-model settling_error keeping peak SNDR >= {TARGET_DB} dB",
        "source": "B",
        "result_kind": "simulated (behavioural model B, uncross-checked)",
        "threshold_settling_error": threshold,
        "threshold_peak_sndr_db": thr_best["sndr_db"],
        "threshold_amplitude_dbfs": thr_best["amplitude_dbfs"],
        "first_failing_settling_error": first_fail,
        "resolution": STEP,
        "target_sndr_db": TARGET_DB,
        "amplitudes_dbfs": AMPLITUDES_DBFS,
        "record_len": a.record_len,
        "analysed_samples": det["analysed_samples"],
        "window": det["window"],
        "bin_bw_hz": det["bin_bw_hz"],
        "band_hz": [0, 20000.0],
        "tone_cycles": cycles,
        "model_limitation": (
            "settling_error is a linear gain factor (1 - settling_error) applied equally to both "
            "integrator inputs, constant over the record. It models the signal-independent part of "
            "incomplete settling only. Slew-limited settling is signal-dependent and generates "
            "distortion this parameter cannot represent, so this threshold is NOT a licence to accept "
            "a transistor-level err_phase of the same size."),
        "scan": scan,
        "numpy": np.__version__,
        "generated_at_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        **bmodel_run.git_state(),
        **bmodel_run.code_state(extra=[__file__]),
    }
    if a.records:
        out["bracket_records"] = {}
        for key, se in (("passing", threshold), ("failing", first_fail)):
            params = dict(model.PARAM_DEFAULTS, settling_error=se)
            path = bmodel_run.save_sweep(params, a.record_len, *sweeps[se], bmodel_run.RECORDS)
            out["bracket_records"][key] = str(path.relative_to(REPO))

    bmodel_run.write_record(a.out, out)
    print(f"threshold settling_error = {threshold} "
          f"(peak SNDR {thr_best['sndr_db']:.2f} dB); first failing = {first_fail}")
    print(f"wrote {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
