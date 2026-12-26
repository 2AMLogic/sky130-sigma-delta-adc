#!/usr/bin/env python3
"""Block-boundary STA with a `din` minimum per corner group (DR-021; #562).

    python3 layout/digital/run_sta_din.py            # klt sta, twice (needs openroad and the PDK)
    python3 layout/digital/run_sta_din.py --check    # the committed evidence still binds; no engine run

One `klt sta` request has one `din` minimum, so the ten DR-008 corners are
split in two:

* `ss1v60`: `ss_100C_1v60` and `ss_n40C_1v60`, which DR-008 maps to `ss`
  1.62 V at 125 and -40 degC. Their minimum is the earliest `bs` edge recorded
  at those two points.
* `rest`: the other eight. Their minimum is the earliest `bs` edge recorded at
  any corner, as in DR-019.

The edges are read from the committed `sim/modulator-tran/` records
(pre-layout, DR-015 crossing not included) and rounded down to 0.1 ns. Each
request is `sta_io_request.json` with its corners cut to the group and `din`
`min_ns` replaced; nothing else differs. That request and its reports are left
as they were.

Evidence is append-only: the run refuses if any output exists.

Exit codes: 0 written, or the committed evidence binds; 1 refused or failed;
2 the pinned klt or PDK cannot be resolved here; 3 drifted (`--check`).
"""
from __future__ import annotations

import argparse
import json
import math
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import run_sta_io as io  # noqa: E402

rs = io.rs
RECORDS = tuple(rs.REPO / "sim/modulator-tran" / n for n in ("record.json", "record-long.json"))
GROUPS = ("ss1v60", "rest")
SS_1V60 = ("ss_100C_1v60", "ss_n40C_1v60")
SS_1V60_SOURCES = {"ss/vclk=1.620_vdda=1.620V/125C", "ss/vclk=1.620_vdda=1.620V/-40C"}
CLOCK_RISE_NS = 10.1      # the records' first rising 50 % crossing of clk
PERIOD_NS = 195.3125
BINDING = HERE / "sta-io-din-decimator.binding.json"


def request_path(group: str) -> pathlib.Path:
    return HERE / f"sta_io_din_{group}_request.json"


def report_path(group: str) -> pathlib.Path:
    return HERE / f"sta-io-din-decimator.{group}.report.json"


def source_edge(group: str) -> tuple:
    """(ns after `clk`, record, corner) of the group's earliest recorded `bs` edge."""
    return min(((t * 1e9) % PERIOD_NS - CLOCK_RISE_NS, record.name, name)
               for record in RECORDS
               for name, corner in json.loads(record.read_text())["corners"].items()
               if group == "rest" or name in SS_1V60_SOURCES
               for t in corner["bs_edge_times_s"])


def din_min_ns(group: str) -> float:
    """The group's earliest recorded edge, rounded down to 0.1 ns."""
    return math.floor(source_edge(group)[0] * 10) / 10


def group_corners(group: str) -> list:
    declared = json.loads(io.REQUEST.read_text())["pdk"]["corners"]
    return [c for c in declared if (c in SS_1V60) == (group == "ss1v60")]


def request(group: str) -> dict:
    doc = json.loads(io.REQUEST.read_text())
    doc["pdk"]["corners"] = group_corners(group)
    doc["constraints"]["input_delays"]["din"]["min_ns"] = din_min_ns(group)
    return doc


def binding() -> dict:
    files = [*RECORDS, *(request_path(g) for g in GROUPS), *(report_path(g) for g in GROUPS)]
    return {p.name: rs.sha256(p) for p in files}


def report_problems(report: dict, group: str) -> list[str]:
    """Why a report is not admitted: DR-019's gates, over this group's corners."""
    problems = rs.producer_problems(report)
    provenance = report.get("provenance") or {}
    corners = report.get("corners") or []
    if report.get("status") != "ok":
        problems.append(f"status is {report.get('status')!r}")
    if [c.get("corner") for c in corners] != request(group)["pdk"]["corners"]:
        problems.append(f"the corners are not the {group} group's, in order")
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
        status = (corner.get("constraint_completeness") or {}).get("status")
        if status != "complete":
            problems.append(f"{name}: constraint_completeness {status!r}")
        paths = corner.get("port_paths") or {}
        for port in io.PORTS:
            for side in ("setup", "hold"):
                record = (paths.get(port) or {}).get(side) or {}
                if record.get("status") != "ok" or record.get("slack_ns") is None:
                    problems.append(f"{name}: no {side} path record for {port}")
    return problems


def committed_problems() -> list[str]:
    outputs = [BINDING, *(report_path(g) for g in GROUPS), *(request_path(g) for g in GROUPS)]
    missing = [p.name for p in (*RECORDS, *outputs) if not p.exists()]
    if missing:
        return [f"{missing[0]} is missing"]
    problems = []
    recorded = json.loads(BINDING.read_text())
    for name, digest in binding().items():
        if recorded.get(name) != digest:
            problems.append(f"{name} is not the file the binding records")
    for group in GROUPS:
        if json.loads(request_path(group).read_text()) != request(group):
            problems.append(f"{request_path(group).name} is not derived from the record")
        problems += report_problems(json.loads(report_path(group).read_text()), group)
    return problems


def regenerate(klt: list[str]) -> int:
    taken = [p.name for p in (BINDING, *(report_path(g) for g in GROUPS),
                              *(request_path(g) for g in GROUPS)) if p.exists()]
    if taken:
        print(f"run_sta_din.py: REFUSE: evidence is append-only and {taken[0]} exists; "
              "nothing was launched", file=sys.stderr)
        return 1
    root = rs.pdk_root(klt)
    reports = {}
    for group in GROUPS:
        request_path(group).write_text(json.dumps(request(group), indent=2) + "\n")
        code, out, err = rs.run_klt(klt, ["sta", str(request_path(group)), "--pdk",
                                          rs.PDK_PIN["variant"], "--pdk-root", root,
                                          "--format", "json"], cwd=rs.REPO)
        report = rs.parse(out)
        problems = report_problems(report, group) if report else [f"klt sta exited {code}: {err[-500:]}"]
        if "/home/" in out:
            problems.append("the report carries an absolute host path")
        if problems:
            print("run_sta_din.py: REFUSE: " + "; ".join(problems), file=sys.stderr)
            return 1
        reports[group] = out
    for group, out in reports.items():
        report_path(group).write_text(out)
    BINDING.write_text(json.dumps(binding(), indent=2) + "\n")
    print("run_sta_din.py: written")
    return 0


def check(klt: list[str]) -> int:
    problems = committed_problems()
    if problems:
        print("run_sta_din.py: DRIFT: " + "; ".join(problems), file=sys.stderr)
        return 3
    root = rs.pdk_root(klt)
    for group in GROUPS:
        code, _, err = rs.run_klt(klt, ["sta", str(request_path(group)), "--check",
                                        str(report_path(group)), "--pdk", rs.PDK_PIN["variant"],
                                        "--pdk-root", root], cwd=HERE)
        if code != 0:
            print(f"run_sta_din.py: klt sta --check {report_path(group).name} exited {code}: "
                  f"{err[-400:]}", file=sys.stderr)
            return 3 if code == 3 else 1
    print("run_sta_din.py: the committed measured-minimum timing evidence binds")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true", help="verify the committed evidence; run nothing")
    a = ap.parse_args()
    try:
        klt = rs.RUN_DRC.pinned_klt()
        return check(klt) if a.check else regenerate(klt)
    except (rs.RUN_DRC.CannotVerify, rs.RUN_DRC.OffPin) as exc:
        print(f"run_sta_din.py: CANNOT VERIFY -- {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
