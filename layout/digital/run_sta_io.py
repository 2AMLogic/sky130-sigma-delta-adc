#!/usr/bin/env python3
"""Block-boundary I/O STA of the routed decimator (DR-019; issue #560).

    python3 layout/digital/run_sta_io.py            # klt sta, twice (needs openroad and the PDK)
    python3 layout/digital/run_sta_io.py --check    # the committed evidence still binds; no engine run

`sta_io_request.json` is `sta_spef_request.json` plus DR-019's I/O delay
budget, output load and `report_ports`; `sta_io_control_request.json` is that
with every output max delay set beyond the clock period, so it must report a
setup violation. Timing violations are results, not refusals: the gates here
admit a report that says which paths miss, and refuse one that did not time
them.

`klt sta --check` re-hashes the DEF and the liberty only, not the request or
the SPEF, so `sta-io-decimator.binding.json` records the sha256 of both
requests and both reports.

Evidence is append-only: the run refuses if any output exists.

Exit codes: 0 written, or the committed evidence binds; 1 refused or failed;
2 the pinned klt or PDK cannot be resolved here; 3 drifted (`--check`).
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import run_spef as rs  # noqa: E402

REQUEST = HERE / "sta_io_request.json"
CONTROL_REQUEST = HERE / "sta_io_control_request.json"
REPORT = HERE / "sta-io-decimator.report.json"
CONTROL_REPORT = HERE / "sta-io-decimator.negative-control.report.json"
BINDING = HERE / "sta-io-decimator.binding.json"
BOUND = (REQUEST, CONTROL_REQUEST, REPORT, CONTROL_REPORT)

OUTPUTS = [f"dout[{i}]" for i in range(16)] + ["dout_valid"]
PORTS = ["din", "rst", *OUTPUTS]


def binding() -> dict:
    return {p.name: rs.sha256(p) for p in BOUND}


def timing_problems(report: dict) -> list[str]:
    """What both reports owe: pinned producer, committed geometry, ten corners."""
    problems = rs.producer_problems(report)
    provenance = report.get("provenance") or {}
    corners = report.get("corners") or []
    declared = json.loads(REQUEST.read_text())["pdk"]["corners"]
    if report.get("status") != "ok":
        problems.append(f"status is {report.get('status')!r}")
    if [c.get("corner") for c in corners] != declared:
        problems.append("the corners are not the declared ten, in order")
    if report.get("spef_content_hash") != f"sha256:{rs.sha256(rs.SPEF)}":
        problems.append("the report's SPEF is not the committed decimator.spef")
    if (provenance.get("input") or {}).get("content_hash") != f"sha256:{rs.sha256(rs.DEF)}":
        problems.append("the timed DEF is not the committed decimator.def")
    if report.get("clock_mode") != "propagated":
        problems.append(f"clock_mode is {report.get('clock_mode')!r}")
    for corner in corners:
        name = corner.get("corner")
        annotation = corner.get("spef_annotation") or {}
        if not annotation.get("annotation_complete") or annotation.get("reader_warning_count") != 0:
            problems.append(f"{name}: SPEF annotation is incomplete or warned")
        if corner.get("timing_status") != "constrained":
            problems.append(f"{name}: timing_status {corner.get('timing_status')!r}")
    return problems


def report_problems(report: dict) -> list[str]:
    """Why a report is not admitted as the block-boundary timing of DR-019."""
    problems = timing_problems(report)
    for corner in report.get("corners") or []:
        name = corner.get("corner")
        status = (corner.get("constraint_completeness") or {}).get("status")
        if status != "complete":
            problems.append(f"{name}: constraint_completeness {status!r}")
        paths = corner.get("port_paths") or {}
        for port in PORTS:
            for side in ("setup", "hold"):
                record = (paths.get(port) or {}).get(side) or {}
                if record.get("status") != "ok" or record.get("slack_ns") is None:
                    problems.append(f"{name}: no {side} path record for {port}")
    return problems


def control_problems(report: dict) -> list[str]:
    """Why the negative control did not do its job."""
    problems = timing_problems(report)
    for corner in report.get("corners") or []:
        if not (corner.get("setup_violation_count") or 0) > 0 or not corner.get("worst_slack_ns", 0) < 0:
            problems.append(f"{corner.get('corner')}: the control reports no setup violation")
    return problems


def committed_problems() -> list[str]:
    missing = [p.name for p in (*BOUND, BINDING) if not p.exists()]
    if missing:
        return [f"{missing[0]} is missing"]
    problems = []
    recorded = json.loads(BINDING.read_text())
    for name, digest in binding().items():
        if recorded.get(name) != digest:
            problems.append(f"{name} is not the file the binding records")
    problems += report_problems(json.loads(REPORT.read_text()))
    problems += control_problems(json.loads(CONTROL_REPORT.read_text()))
    return problems


def regenerate(klt: list[str]) -> int:
    taken = [p.name for p in (REPORT, CONTROL_REPORT, BINDING) if p.exists()]
    if taken:
        print(f"run_sta_io.py: REFUSE: evidence is append-only and {taken[0]} exists; "
              "nothing was launched", file=sys.stderr)
        return 1
    root = rs.pdk_root(klt)
    outputs = []
    for request, gate in ((REQUEST, report_problems), (CONTROL_REQUEST, control_problems)):
        code, out, err = rs.run_klt(klt, ["sta", str(request), "--pdk", rs.PDK_PIN["variant"],
                                          "--pdk-root", root, "--format", "json"], cwd=rs.REPO)
        report = rs.parse(out)
        problems = gate(report) if report else [f"klt sta exited {code}: {err[-500:]}"]
        if "/home/" in out:
            problems.append("the report carries an absolute host path")
        if problems:
            print("run_sta_io.py: REFUSE: " + "; ".join(problems), file=sys.stderr)
            return 1
        outputs.append(out)
    REPORT.write_text(outputs[0])
    CONTROL_REPORT.write_text(outputs[1])
    BINDING.write_text(json.dumps(binding(), indent=2) + "\n")
    print(f"{REPORT.name}: written")
    return 0


def check(klt: list[str]) -> int:
    problems = committed_problems()
    if problems:
        print("run_sta_io.py: DRIFT: " + "; ".join(problems), file=sys.stderr)
        return 3
    root = rs.pdk_root(klt)
    for request, report in ((REQUEST, REPORT), (CONTROL_REQUEST, CONTROL_REPORT)):
        code, _, err = rs.run_klt(klt, ["sta", str(request), "--check", str(report),
                                        "--pdk", rs.PDK_PIN["variant"], "--pdk-root", root], cwd=HERE)
        if code != 0:
            print(f"run_sta_io.py: klt sta --check {report.name} exited {code}: {err[-400:]}",
                  file=sys.stderr)
            return 3 if code == 3 else 1
    print("run_sta_io.py: the committed I/O timing evidence binds")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true", help="verify the committed evidence; run nothing")
    a = ap.parse_args()
    try:
        klt = rs.RUN_DRC.pinned_klt()
        return check(klt) if a.check else regenerate(klt)
    except (rs.RUN_DRC.CannotVerify, rs.RUN_DRC.OffPin) as exc:
        print(f"run_sta_io.py: CANNOT VERIFY -- {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
