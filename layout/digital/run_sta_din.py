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

Each record must declare, and hold complete edge samples for, every DR-002
anchor: a corner that has gone missing can only raise a minimum.

Evidence is append-only. One writer stages both runs and publishes the binding
last, after both reports pass their gates. klt names its Tcl and metrics files
by design and corner under the request's directory, so the grouped runs happen
in a private directory, apart from `run_sta_io.py`'s scratch.

Exit codes: 0 written, or the committed evidence binds; 1 refused or failed;
2 the pinned klt or PDK cannot be resolved here; 3 drifted (`--check`).
"""
from __future__ import annotations

import argparse
import fcntl
import json
import math
import os
import pathlib
import shutil
import sys
import tempfile
from contextlib import ExitStack

HERE = pathlib.Path(__file__).resolve().parent

if __name__ == "__main__":
    sys.path.insert(0, str(HERE.parents[1] / "scripts"))
    import artifacts
    artifacts.driver(__file__, [artifacts.DEF], output_dir=HERE)

sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1] / "sim"))

import run_sta_io as io  # noqa: E402
from settling_common import ANCHOR_POINTS  # noqa: E402

rs = io.rs
RECORDS = tuple(rs.REPO / "sim/modulator-tran" / n for n in ("record.json", "record-long.json"))
GROUPS = ("ss1v60", "rest")
SS_1V60 = ("ss_100C_1v60", "ss_n40C_1v60")
ANCHORS = {f"{p}/vclk={v:.3f}_vdda={v:.3f}V/{t:g}C" for p, v, t in ANCHOR_POINTS}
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
    edges = []
    for record in RECORDS:
        doc = json.loads(record.read_text())
        declared = {(a.get("process"), a.get("vdda_v"), a.get("temperature_c"))
                    for a in (doc.get("corner_set") or {}).get("anchors") or []}
        if declared != set(ANCHOR_POINTS):
            raise ValueError(f"{record.name}: the declared anchors are not the DR-002 anchor set")
        corners = doc.get("corners") or {}
        missing = ANCHORS - corners.keys()
        if missing:
            raise ValueError(f"{record.name}: missing anchor corner {', '.join(sorted(missing))}")
        for name, corner in corners.items():
            if group == "ss1v60" and name not in SS_1V60_SOURCES:
                continue
            times = (corner or {}).get("bs_edge_times_s")
            if not isinstance(times, list) or not times:
                raise ValueError(f"{record.name}: {name} has no bs edge samples")
            if corner.get("bs_edges_truncated") is not False:
                raise ValueError(f"{record.name}: {name} requires bs_edges_truncated=false")
            if corner.get("bs_edges") != len(times):
                raise ValueError(f"{record.name}: {name} bs_edges={corner.get('bs_edges')!r} "
                                 f"but {len(times)} samples were recorded")
            if not all(type(t) in (int, float) and math.isfinite(t) for t in times):
                raise ValueError(f"{record.name}: {name} has invalid bs edge times")
            edges.extend(((t * 1e9) % PERIOD_NS - CLOCK_RISE_NS, record.name, name) for t in times)
    return min(edges)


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


def evidence_paths() -> list[pathlib.Path]:
    return [*(request_path(g) for g in GROUPS), *(report_path(g) for g in GROUPS)]


def binding(staged: dict[pathlib.Path, pathlib.Path] | None = None) -> dict:
    """Hash the evidence under its final names, even before publication."""
    files = staged if staged is not None else {p: p for p in evidence_paths()}
    hashes = {p.name: rs.sha256(p) for p in RECORDS}
    hashes.update({path.name: rs.sha256(source) for path, source in files.items()})
    return hashes


def report_problems(report: dict, group: str) -> list[str]:
    """Why a report is not admitted: DR-019's gates, over this group's corners."""
    problems = rs.producer_problems(report)
    provenance = report.get("provenance") or {}
    corners = report.get("corners") or []
    if report.get("status") != "ok":
        problems.append(f"status is {report.get('status')!r}")
    if [c.get("corner") for c in corners] != group_corners(group):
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
    missing = [p.name for p in (*RECORDS, *evidence_paths(), BINDING) if not p.exists()]
    if missing:
        return [f"{missing[0]} is missing"]
    problems = []
    recorded = json.loads(BINDING.read_text())
    for name, digest in binding().items():
        if recorded.get(name) != digest:
            problems.append(f"{name} is not the file the binding records")
    try:
        requests = {group: request(group) for group in GROUPS}
    except ValueError as exc:
        return [*problems, str(exc)]
    for group in GROUPS:
        if json.loads(request_path(group).read_text()) != requests[group]:
            problems.append(f"{request_path(group).name} is not derived from the record")
        problems += report_problems(json.loads(report_path(group).read_text()), group)
    return problems


def private_directory(cleanup: ExitStack) -> pathlib.Path:
    """A klt request directory of this run's own, under HERE so it can be hard-linked from."""
    private = pathlib.Path(cleanup.enter_context(
        tempfile.TemporaryDirectory(dir=HERE, prefix=".sta-din-")))
    # klt resolves the DEF and SPEF beside the request, and reports the link targets.
    base = json.loads(io.REQUEST.read_text())
    for name in (base["def"], base["spef"]):
        (private / name).symlink_to(HERE / name)
    return private


def stage(directory: pathlib.Path, path: pathlib.Path, contents: str) -> pathlib.Path:
    staged = directory / path.name
    staged.write_text(contents)
    return staged


def publish(staged: dict[pathlib.Path, pathlib.Path]) -> None:
    """Link complete files without overwriting existing evidence. Roll back only our links."""
    with ExitStack() as rollback:
        for path, source in staged.items():
            path.hardlink_to(source)
            rollback.callback(path.unlink)
        rollback.pop_all()


def run_group(klt: list[str], root: str, group: str, path: pathlib.Path) -> str:
    """Return the exact report bytes as text only after the group's gates pass."""
    code, out, err = rs.run_klt(klt, ["sta", str(path), "--pdk", rs.PDK_PIN["variant"],
                                      "--pdk-root", root, "--format", "json"], cwd=rs.REPO)
    if code != 0:
        raise ValueError(f"{group}: klt sta exited {code}: {err[-500:]}")
    report = json.loads(out)
    if not isinstance(report, dict) or "error" in report:
        raise ValueError(f"{group}: klt sta did not return a report")
    problems = report_problems(report, group)
    if "/home/" in out:
        problems.append("the report carries an absolute host path")
    if problems:
        raise ValueError("; ".join(problems))
    return out


def regenerate(klt: list[str], output_dir: pathlib.Path | None = None) -> int:
    output_dir = output_dir or HERE
    try:
        with ExitStack() as cleanup:
            # All writers share this lock even when their input trees differ.
            directory = os.open(output_dir, os.O_RDONLY)
            cleanup.callback(os.close, directory)
            fcntl.flock(directory, fcntl.LOCK_EX | fcntl.LOCK_NB)
            for evidence in (*evidence_paths(), BINDING):
                path = output_dir / evidence.name
                if path.exists() or path.is_symlink():
                    raise ValueError(f"evidence is append-only and {path.name} exists; nothing was launched")

            requests = {g: json.dumps(request(g), indent=2) + "\n" for g in GROUPS}
            private = private_directory(cleanup)
            staged = {}
            for group in GROUPS:
                staged[request_path(group)] = stage(private, request_path(group), requests[group])
            root = rs.pdk_root(klt)
            for group in GROUPS:
                out = run_group(klt, root, group, staged[request_path(group)])
                staged[report_path(group)] = stage(private, report_path(group), out)
            staged[BINDING] = stage(private, BINDING, json.dumps(binding(staged), indent=2) + "\n")
            # The verified input tree can be on a different filesystem. Finish
            # copying into private, destination-local files before linking them.
            if output_dir != HERE:
                local = pathlib.Path(cleanup.enter_context(
                    tempfile.TemporaryDirectory(dir=output_dir, prefix=".sta-din-")))
                staged = {output_dir / p.name: shutil.copyfile(src, local / p.name)
                          for p, src in staged.items()}
            publish(staged)
    except BlockingIOError:
        print("run_sta_din.py: REFUSE: another writer is regenerating the evidence", file=sys.stderr)
        return 1
    except (OSError, ValueError) as exc:
        print(f"run_sta_din.py: REFUSE: {exc}", file=sys.stderr)
        return 1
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
    print("run_sta_din.py: the committed simulated-minimum timing evidence binds")
    return 0


def main(*, output_dir: pathlib.Path = HERE) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true", help="verify the committed evidence; run nothing")
    a = ap.parse_args()
    try:
        klt = rs.RUN_DRC.pinned_klt()
        return check(klt) if a.check else regenerate(klt, output_dir)
    except (rs.RUN_DRC.CannotVerify, rs.RUN_DRC.OffPin) as exc:
        print(f"run_sta_din.py: CANNOT VERIFY -- {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
