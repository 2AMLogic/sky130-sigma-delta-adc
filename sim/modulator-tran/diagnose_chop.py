#!/usr/bin/env python3
"""Explain a rejected, fully simulated nominal chopper transient (#533)."""
import argparse
import json
from pathlib import Path
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import run_tran as tran


def diagnose(artifacts, long):
    pin = json.loads((tran.REPO / "sim/pdk.json").read_text())
    with tempfile.TemporaryDirectory(dir=HERE.parent, prefix=".modulator-tran-") as tmp:
        bench = tran.staged_bench(Path(tmp), long, True)
        tran.B = bench
        hashes = tran.shas()
        stem = f"{bench.TAG}-tt.json"
        request_file = artifacts / f"request-{stem}"
        report_file = artifacts / f"report-{stem}"
        req, rep = (json.loads(p.read_text()) for p in (request_file, report_file))
        expected = tran.nominal_request(json.loads(bench.REQUEST.read_text()))
        timeout = req["options"]["timeout_s"]
        if not isinstance(timeout, int) or timeout <= 0:
            raise ValueError("invalid probe timeout")
        expected["options"]["timeout_s"] = timeout
        if req != expected or not tran.identity_matches(rep, pin, hashes):
            raise ValueError("request or circuit differs from the native chopper bench")
        core = rep["corners"]
        if (len(core) != 1 or core[0]["status"] not in ("pass", "fail")
                or any(core[0][k] != v for k, v in expected["corners"]["units"][0].items())):
            raise ValueError("want one completed nominal simulation")
        corners, samples = tran.extract(rep, bench.REC_CLOCKS)
        if not tran.scalar_sample_gates(corners, samples, rep["measurements"], bench.N_REC * bench.TPER):
            raise ValueError("incomplete or inconsistent samples, limits or power")
        c, = corners.values()
        if c["chop_clock"]["alternates_each_clock"]:
            raise ValueError("divider qualified on this window, use the native record")
        return {"fixture": "Nominal driven first-stage chopper, failed polarity admission",
                "qualification": "rejected", "corner": core[0]["corner_id"], "recorded_clocks": bench.N_REC,
                "pdk_sources_stamp": pin["sources_stamp"], "engine": rep["environment"]["engine_version"],
                "klt": rep["provenance"]["klt_version"], **hashes,
                "executed_request_sha256": tran.sha256(request_file), "report_sha256": tran.sha256(report_file),
                "runtime_s": c["runtime_s"], "native_status": core[0]["status"], "chop_clock": c["chop_clock"],
                "scalar_diagnostics": {k: {"value": c[k], "status": c["measurement_status"][k]}
                                       for k in ("phi1_edges", "bs_edges", "p_ana", "o1_swing_pp", "o2_swing_pp")},
                "solver_diagnostics": c["diagnostics"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("artifacts", type=Path)
    parser.add_argument("--long", action="store_true")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("the output already exists")
    record = diagnose(args.artifacts, args.long)
    with args.output.open("x") as f:
        json.dump(record, f, indent=2, allow_nan=False)
        f.write("\n")


if __name__ == "__main__":
    main()
