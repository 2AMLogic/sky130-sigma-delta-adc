"""Reproduce DR-007's ideal coefficient comparison and row-2 amplitude sweep.

    python3 -I sim/bmodel/dr007_sweep.py NEW_RECORD.json
"""
import argparse
import pathlib
import sys

import numpy as np

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import model
import run
import sndr


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=pathlib.Path)
    args = parser.parse_args()

    params = model.load_params(HERE / "ideal.json")
    n = 2**16
    cycles = sndr.odd_cycles(n)
    decim = sndr.DECIM
    warmup = run.WARMUP_OUT
    start = warmup * decim
    window = slice(start, start + n * decim)
    ceiling = 20 * np.log10(0.5)  # row 11's exact peak differential input
    amplitudes = [a for a in run.AMPLITUDES_DBFS if a < ceiling] + [ceiling]
    chosen = (model.C1, model.C2)
    sweep = []
    comparison = []
    for c1, c2 in [(0.5, 0.5), (0.35, 0.35), chosen, (0.3, 0.4), (0.28, 0.3), (0.25, 0.5)]:
        model.C1, model.C2 = c1, c2
        for amp in amplitudes if (c1, c2) == chosen else [ceiling]:
            u = model.tone_input(10**(amp / 20), cycles, n, decim, warmup, params)
            # The sinc³ filter needs two more input blocks for its last output.
            # After an integer number of periods the ideal tone repeats.
            u = np.concatenate((u, u[start:start + 2 * decim]))
            y, x1, x2 = model.modulate_with_states(u, params)
            output = sndr.sinc3_decimate(y)[warmup:]
            if len(output) != n:
                raise ValueError(f"Expected {n} output samples, got {len(output)}")
            db, details = sndr.sndr_db(output, cycles)
            if (c1, c2) == chosen:
                sweep.append({"amplitude_dbfs": amp, "sndr_db": db})
            if amp == ceiling:
                comparison.append({"c1": c1, "c2": c2, "sndr_db": db,
                                   "x1_vpp": run.FS_VOLTS * np.ptp(x1[window]),
                                   "x2_vpp": run.FS_VOLTS * np.ptp(x2[window])})

    best = max(sweep, key=lambda row: row["sndr_db"])
    record = {
        "source": "B", "corner": "none (ideal parameters)",
        "cross_check": "none (ideal parameters)", "params": params,
        "record_len": n, "modulator_clocks": n * decim, "fs_hz": model.FS_HZ,
        "warmup_clocks_discarded": start, "extra_filter_clocks": 2 * decim,
        "decimation": {"filter": "sinc^3 float64", "factor": decim},
        "band_hz": [0, sndr.BW_HZ], "fout_hz": sndr.FOUT_HZ, "tone_cycles": cycles,
        "tone_hz": cycles * sndr.FOUT_HZ / n, **details,
        "loop": run.LOOP, "sweep": sweep, "peak_sndr_db": best["sndr_db"],
        "amplitude_dbfs": best["amplitude_dbfs"], "fs_volts": run.FS_VOLTS,
        "comparison_amplitude_fs": 0.5, "coefficient_comparison": comparison,
        "numpy": np.__version__, **run.git_state(), **run.code_state(extra=[__file__]),
    }
    run.write_record(args.output, record)


if __name__ == "__main__":
    main()
