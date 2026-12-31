#!/usr/bin/env python3
"""Measure the #559 nominal-interconnect TT/SS slew pairs and negative control.

Run with pinned klt/PDK and OpenROAD on PATH. Outputs a compact report with
all qualifying observations (connected instance output pin, net, rise/fall,
TT slew, SS slew), plus the ten-corner negative-control counts. Baseline files
are read at the immutable #559 revision; the current committed route is untouched.
"""
import argparse
import csv
import hashlib
import json
import math
import os
import pathlib
import statistics
import subprocess
import tempfile

import run_spef as rs

HERE = pathlib.Path(__file__).resolve().parent
BASE = "c23693e3c80d04ca45c8587f9ac1dd3f5af26f15"
TT = "tt_025C_1v80"
SS = "ss_n40C_1v60"
THRESHOLD = 0.3
FILES = ("decimator.def", "decimator.spef", "decimator_pnr.v", "sta_spef_request.json")
REPORT = HERE / "slew-baseline.report.json"
TCL = """\
set library $::env(SLEW_LIBRARY)
set corner $::env(SLEW_CORNER)
set base $::env(SLEW_BASELINE)
read_lef $library/techlef/sky130_fd_sc_hd__nom.tlef
read_lef $library/lef/sky130_fd_sc_hd.lef
read_def $base/decimator.def
read_liberty $library/lib/sky130_fd_sc_hd__$corner.lib
set_cmd_units -time ns -capacitance pF
create_clock -name clk -period 195.3125 [get_ports clk]
set_propagated_clock [get_clocks clk]
read_spef $base/decimator.spef
set out [open $base/$corner.tsv w]
puts $out "pin\\tnet\\trise_ns\\tfall_ns"
foreach net [get_nets *] {
    foreach pin [get_pins -quiet -of_objects $net -filter "direction==output"] {
        puts $out "[get_full_name $pin]\\t[get_full_name $net]\\t[get_property $pin slew_max_rise]\\t[get_property $pin slew_max_fall]"
    }
}
close $out
exit
"""


def read_observations(path):
    """Each key identifies a single connected driver pin *and* transition."""
    observations = {}
    with path.open() as stream:
        for row in csv.DictReader(stream, delimiter="\t"):
            for edge in ("rise", "fall"):
                key = (row["pin"], row["net"], edge)
                slew = float(row[edge + "_ns"])
                if key in observations or not math.isfinite(slew) or slew < 0:
                    raise ValueError(f"invalid or duplicate observation {key}: {slew}")
                observations[key] = slew
    return observations


def pair_observations(tt, ss):
    if tt.keys() != ss.keys() or not tt:
        raise ValueError("TT and SS do not cover the same driver pins and transitions")
    return [[*key, tt[key], ss[key]] for key in sorted(tt)]


def summarize(pairs):
    """Select transitions above 0.3 ns at TT; count distinct affected nets."""
    qualifying = [row for row in pairs if row[3] > THRESHOLD]
    ratios = [row[4] / row[3] for row in qualifying]
    over_target = [row for row in qualifying if row[3] > 0.5]
    return {
        "qualifying_observation_count": len(qualifying),
        "qualifying_driver_count": len({row[0] for row in qualifying}),
        "ratio_min": min(ratios), "ratio_median": statistics.median(ratios), "ratio_max": max(ratios),
        "tt_over_0p5_observation_count": len(over_target),
        "tt_over_0p5_net_count": len({row[1] for row in over_target}),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdk-root", help="override the pinned PDK's search root")
    args = parser.parse_args()
    klt = rs.RUN_DRC.pinned_klt()
    pdk_root = args.pdk_root or rs.pdk_root(klt)
    library = pathlib.Path(pdk_root) / rs.PDK_PIN["variant"] / "libs.ref/sky130_fd_sc_hd"
    engine = subprocess.check_output(["openroad", "-version"], text=True).strip()
    with tempfile.TemporaryDirectory(prefix=".slew-baseline-", dir=HERE) as work:
        base = pathlib.Path(work)
        for name in FILES:
            (base / name).write_bytes(subprocess.check_output(
                ["git", "show", f"{BASE}:layout/digital/{name}"], cwd=rs.REPO))
        result = subprocess.run([*klt, "sta", str(base / FILES[-1]), "--pdk", rs.PDK_PIN["variant"],
                                 "--pdk-root", str(pdk_root), "--format", "json"],
                                cwd=rs.REPO, check=True, capture_output=True, text=True)
        sta = json.loads(result.stdout)
        if (rs.producer_problems(sta) or sta["status"] != "ok"
                or sta["provenance"]["input"]["content_hash"] != f"sha256:{rs.sha256(base / FILES[0])}"
                or sta["spef_content_hash"] != f"sha256:{rs.sha256(base / FILES[1])}"):
            raise ValueError("baseline STA provenance/status mismatch")
        counts = {}
        for corner in sta["corners"]:
            checks = corner["electrical_checks"]
            if (checks["parasitics_source"] != "spef" or not corner["spef_annotation"]["annotation_complete"]
                    or corner["timing_status"] != "constrained"
                    or any(checks[name]["coverage"] != "checked" for name in ("max_transition", "max_capacitance"))):
                raise ValueError(f"unchecked baseline corner {corner['corner']}")
            counts[corner["corner"]] = {
                "max_transition": checks["max_transition"]["violation_count"],
                "max_capacitance": checks["max_capacitance"]["violation_count"],
                "setup": corner["setup_violation_count"], "hold": corner["hold_violation_count"],
            }
        script = base / "slew.tcl"
        script.write_text(TCL)
        for corner in (TT, SS):
            subprocess.run(["openroad", "-exit", str(script)], cwd=rs.REPO, check=True, env={
                **os.environ, "SLEW_LIBRARY": str(library), "SLEW_CORNER": corner,
                "SLEW_BASELINE": str(base),
            }, stdout=subprocess.DEVNULL)
        pairs = pair_observations(read_observations(base / f"{TT}.tsv"),
                                  read_observations(base / f"{SS}.tsv"))
        report = {
            "baseline_commit": BASE, "klt_version": rs.KLT_PIN,
            "openroad_version": engine, "pdk_sources_stamp": rs.PDK_PIN["sources_stamp"],
            "content_sha256": {name: rs.sha256(base / name) for name in FILES},
            "liberty_sha256": {corner: rs.sha256(library / "lib" / f"sky130_fd_sc_hd__{corner}.lib")
                               for corner in (TT, SS)},
            "tt_corner": TT, "ss_corner": SS, "tt_threshold_ns": THRESHOLD,
            "connected_driver_count": len({row[0] for row in pairs}),
            "paired_observation_count": len(pairs),
            "paired_observations_sha256": hashlib.sha256(json.dumps(pairs).encode()).hexdigest(),
            "summary": summarize(pairs),
            "columns": ["driver_pin", "net", "transition", "tt_ns", "ss_ns"],
            "qualifying_observations": [row for row in pairs if row[3] > THRESHOLD],
            "negative_control": counts,
        }
    REPORT.write_text(json.dumps(report, indent=2) + "\n")
    print(f"{REPORT.name}: {report['summary']}")


if __name__ == "__main__":
    main()
