#!/usr/bin/env python3
"""Decimator power P_dig on the routed layout (spec row 13; issue #35).

    python3 -I layout/digital/power/run_power.py             # vectors, activity, the klt sta runs, the record
    python3 -I layout/digital/power/run_power.py --check     # the committed evidence still binds; no engine

Three steps, in one run:

1. make_vectors.py renders decimator_power_vectors.v from the long
   transistor-level record and the bit-exact model.
2. `klt functional-verification` runs power_tb.v on the routed gate netlist
   (zero delay, Icarus) and dumps the DUT's nets; vcd_activity.py reduces the
   trace to per-net toggles and duties per anchor, and to the one global
   activity/duty pair `klt sta` can take. The bench compares every output word
   with the model, so an activity is recorded only with a functional pass.
3. `klt sta` on the routed DEF with the extracted SPEF, once per anchor vector
   at the ten declared liberty corners, with that pair in
   `constraints.power_activity`; `estimated_power_mw` is P_dig.

power-decimator.json then reads the seven reports onto the 45 DR-002 points: a
point with a liberty stand-in (DR-008's map in layout/README.md) is reported,
with its own anchor's vector where the record has one and with the range over
all seven otherwise; a point without one is a miss, recorded as a miss.

Evidence is append-only: the run refuses before it launches anything if any
output exists, and it writes nothing unless every gate passes. It refuses a klt
that is not the .github/klt-version pin and a PDK whose stamp differs from
sim/pdk.json. layout/digital/run_spef.py writes the SPEF this bench consumes.

Exit codes: 0 the record was written, or the committed one still binds; 1 a
refused or failed run; 2 the pinned klt or the pinned PDK cannot be resolved
here; 3 the committed evidence drifted (`--check`).
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import pathlib
import re
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
DIGITAL = HERE.parent
REPO = HERE.parents[2]
sys.path.insert(0, str(HERE))

import make_vectors as mv  # noqa: E402
import vcd_activity as va  # noqa: E402

SCRATCH = HERE / ".klt" / "activity"
ACTIVITY_REQUEST = HERE / "activity_request.json"
ACTIVITY_REPORT = HERE / "activity-decimator.report.json"
ACTIVITY_RECORD = HERE / "activity-decimator.json"
POWER_RECORD = HERE / "power-decimator.json"
SPEF = DIGITAL / "decimator.spef"
SPEF_STA = DIGITAL / "sta-spef-decimator.report.json"
DEF = DIGITAL / "decimator.def"
STA_REQUEST = DIGITAL / "sta_request.json"
VCD = SCRATCH / "sim_build_icarus" / "power.vcd"
KLT_PIN = (REPO / ".github/klt-version").read_text().strip()
PDK_PIN = json.loads((REPO / "sim/pdk.json").read_text())

PROCESS = ("tt", "ss", "ff", "sf", "fs")
TEMPERATURES = (-40, 27, 125)
SUPPLIES = (1.62, 1.80, 1.98)

#: DR-008's normative stand-in map (layout/README.md): liberty corner -> DR-002 point.
STAND_INS = {
    "tt_025C_1v80": ("tt", 27, 1.80),
    "tt_100C_1v80": ("tt", 125, 1.80),
    "ss_100C_1v60": ("ss", 125, 1.62),
    "ss_n40C_1v60": ("ss", -40, 1.62),
    "ss_n40C_1v76": ("ss", -40, 1.80),
    "ff_100C_1v65": ("ff", 125, 1.62),
    "ff_n40C_1v65": ("ff", -40, 1.62),
    "ff_n40C_1v76": ("ff", -40, 1.80),
    "ff_100C_1v95": ("ff", 125, 1.98),
    "ff_n40C_1v95": ("ff", -40, 1.98),
}

MISS = ("the pinned sky130_fd_sc_hd ships no liberty file at or above 1.60 V for this "
        "point, so no klt sta run can report power here (DR-016; the gap DR-008 declares)")


def _load_run_drc():
    spec = importlib.util.spec_from_file_location("run_drc_for_power", DIGITAL.parent / "run_drc.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


RUN_DRC = _load_run_drc()


def sha256(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def rel(path: pathlib.Path) -> str:
    return path.resolve().relative_to(REPO.resolve()).as_posix()


def dr002_points() -> list[tuple[str, int, float]]:
    return [(p, t, v) for p in PROCESS for t in TEMPERATURES for v in SUPPLIES]


def sta_request_path(anchor: str) -> pathlib.Path:
    return HERE / f"sta-power-{anchor}.request.json"


def sta_report_path(anchor: str) -> pathlib.Path:
    return HERE / f"sta-power-{anchor}.report.json"


def sta_request(activity: float, duty: float) -> dict:
    """The `klt sta` request for one anchor vector: the STA of record plus its activity."""
    sta = json.loads(STA_REQUEST.read_text())
    return {
        "schema": "klt.sta.request/1",
        "def": "../decimator.def",
        "hdl_toplevel": sta["hdl_toplevel"],
        "geometry_source": sta["geometry_source"],
        "spef": "../decimator.spef",
        "pdk": {"cell_library": sta["pdk"]["cell_library"], "corners": sta["pdk"]["corners"]},
        "constraints": {**sta["constraints"],
                        "power_activity": {"activity": activity, "duty": duty}},
    }


def def_nets(text: str) -> list[str]:
    """The net names of a DEF's NETS section, unescaped."""
    section = re.search(r"^NETS \d+ ;\n(.*?)^END NETS", text, re.M | re.S)
    if section is None:
        raise ValueError("the DEF has no NETS section")
    return [m.group(1).replace("\\", "") for m in re.finditer(r"^\s*-\s+(\S+)", section[1], re.M)]


def bench_log(text: str) -> list[dict]:
    """The bench's own accounting per anchor, from its transcript."""
    rows = {}
    for line in text.splitlines():
        found = re.match(r"^POWER_BENCH anchor=(\d+) (.*)$", line)
        if found:
            rows.setdefault(int(found[1]), {}).update(
                (k, int(v)) for k, v in re.findall(r"(\w+)=(-?\d+)", found[2]))
    return [rows[a] for a in sorted(rows)]


def build_activity(anchors: list[dict], trace: dict, log: str, vcd_sha: str,
                   report_sha: str) -> dict:
    """activity-decimator.json from one `klt functional-verification` run."""
    rows = bench_log(log)
    if len(rows) != len(anchors) or len(trace["windows"]) != len(anchors):
        raise ValueError(f"{len(anchors)} anchors but the bench logged {len(rows)} and the "
                         f"trace holds {len(trace['windows'])} windows")
    variables = trace["variables"]
    design = def_nets(DEF.read_text())
    blocks = {}
    for entry, row, window in zip(anchors, rows, trace["windows"]):
        moments = va.moments(variables, window)
        blocks[entry["id"]] = {
            "point": entry["point_id"], "samples": entry["samples"],
            "samples_sha256": entry["samples_sha256"],
            "clocks": row["clocks"], "strobes": row["strobes"],
            "mismatches": row["mismatches"], "xwords": row["xwords"],
            **moments,
            "toggles_per_net": window["toggles"],
            "high_ps_per_net": window["high"],
        }
    return {
        "schema_version": 1,
        "kind": "decimator-power-activity",
        "result_kind": "simulated (Icarus, zero-delay gate level); never measured",
        "dut": {"file": rel(DIGITAL / "decimator_pnr.v")},
        "bench": {"file": rel(HERE / "power_tb.v"), "request": rel(ACTIVITY_REQUEST),
                  "report": rel(ACTIVITY_REPORT), "report_sha256": report_sha},
        "vectors": {"file": rel(mv.OUTPUT), "sha256": sha256(mv.OUTPUT),
                    "source": "simulated (ngspice, transistor-level); the per-clock comparator "
                              "output of the long full-modulator transient, source T",
                    "record_length_clocks": mv.N_CLOCKS, "output_words": mv.N_WORDS},
        "window": ("half-open, from the first clock edge that samples the record to the one "
                   "after the last: 4096 clocks. The reset comes before it; the filter's "
                   "start-up is inside it"),
        "population": ("every net of the DUT's own scope that the trace carries, per bit: "
                       "the routed nets, the primary inputs and outputs among them"),
        "activity": ("toggles per bit per clock, averaged over the population; a toggle is a "
                     "0-1 or 1-0 change between known values anywhere in the window, "
                     "delta-cycle glitches included"),
        "duty": "fraction of the window a bit spends high, averaged over the population",
        "trace": {"file": rel(VCD), "sha256": vcd_sha, "time_unit_ps": True,
                  "design_nets": len(design), "untraced_nets": va.untraced_nets(design, variables)},
        "nets": [name for _, name, _ in variables],
        "widths": [width for _, _, width in variables],
        "anchors": blocks,
    }


def build_power(anchors: list[dict], activity: dict, reports: dict[str, dict],
                report_shas: dict[str, str]) -> dict:
    """power-decimator.json: the seven sta reports read onto the 45 DR-002 points."""
    corners = json.loads(STA_REQUEST.read_text())["pdk"]["corners"]
    by_point = {entry["point"]: entry["id"] for entry in anchors}
    matrix = {corner: {} for corner in corners}
    vectors = []
    for entry in anchors:
        anchor = entry["id"]
        basis = (reports[anchor].get("corners") or [{}])[0].get("power_basis") or {}
        vectors.append({"anchor": anchor, "point": entry["point_id"],
                        "activity": basis.get("activity"), "duty": basis.get("duty"),
                        "report": rel(sta_report_path(anchor)), "report_sha256": report_shas[anchor]})
        for corner in reports[anchor].get("corners") or []:
            matrix[corner["corner"]][anchor] = corner["estimated_power_mw"]
    points = []
    for process, temperature, supply in dr002_points():
        point = (process, temperature, supply)
        corner = next((c for c, p in STAND_INS.items() if p == point), None)
        row = {"id": mv.point_id(*point), "liberty_corner": corner, "vector": by_point.get(point)}
        if corner is None:
            row.update(status="miss", reason=MISS, p_dig_mw=None)
        elif point in by_point:
            row.update(status="reported", vector_match=True, p_dig_mw=matrix[corner][by_point[point]])
        else:
            values = [v for v in matrix[corner].values() if v is not None]
            row.update(status="reported", vector_match=False,
                       p_dig_mw={"min": min(values), "max": max(values)} if values else None,
                       vectors="no anchor vector is at this point; the range is over all seven")
        points.append(row)
    reported = [p for p in points if p["status"] == "reported"]
    complete = [(v, c, a) for c in corners for a, v in matrix[c].items() if v is not None]
    worst = max(complete) if complete else (None, None, None)
    return {
        "schema_version": 1,
        "kind": "decimator-power",
        "result_kind": "simulated (OpenSTA report_power on the routed DEF with the extracted "
                       "SPEF); never measured",
        "spec_row": 13,
        "quantity": "P_dig: the decimation filter's power on VDDD, reported separately from P_ana",
        "basis": {
            "tool": "klt sta constraints.power_activity -> set_power_activity -global",
            "model": ("one activity and one duty for every pin of the design, each the mean "
                      "over the routed nets of a zero-delay gate-level run on a named vector "
                      "(activity-decimator.json); the tool takes no per-pin or per-instance "
                      "input, so a net is not timed at its own rate"),
            "parasitics": "the extracted SPEF of layout/digital/decimator.gds "
                          "(layout/digital/spef-decimator.report.json)",
            "clock": "clk at 195.3125 ns (fs = 5.12 MHz, spec row 5)",
            "excludes": "the clock driver, the input and output loads, and the modulator",
        },
        "liberty_corners": corners,
        "stand_in_map": {corner: mv.point_id(*point) for corner, point in STAND_INS.items()},
        "vectors": vectors,
        "matrix_mw": matrix,
        "points": points,
        "summary": {
            "points": len(points),
            "reported": len(reported),
            "reported_with_own_vector": sum(p["vector_match"] for p in reported),
            "miss": len(points) - len(reported),
            "worst_mw": {"value": worst[0], "liberty_corner": worst[1], "vector": worst[2]},
        },
    }


def record_problems(power: dict, activity: dict, reports: dict[str, dict], spef_sha: str,
                   report_shas: dict[str, str]) -> list[str]:
    """Why the evidence is not admitted as the P_dig record; `report_shas` is per anchor."""
    problems = []
    summary = power["summary"]
    grid = [mv.point_id(*point) for point in dr002_points()]
    if [p["id"] for p in power["points"]] != grid:
        problems.append("the 45 DR-002 points are not the grid, in order")
    if summary["points"] != len(power["points"]) or summary["reported"] + summary["miss"] != 45:
        problems.append("the 45 DR-002 points are not all accounted for")
    if sorted(v["anchor"] for v in power["vectors"]) != sorted(activity["anchors"]):
        problems.append("the sta reports and the activity record do not cover the same vectors")
    if summary["reported"] != 10 or summary["miss"] != 35:
        problems.append("ten DR-002 points have a liberty stand-in and 35 do not")
    if set(STAND_INS) != set(power["liberty_corners"]):
        problems.append("the stand-in map is not the declared corner set")
    for vector in power["vectors"]:
        anchor = vector["anchor"]
        report = reports[anchor]
        corners = report.get("corners") or []
        if report.get("status") != "ok" or len(corners) != len(power["liberty_corners"]):
            problems.append(f"{anchor}: klt sta status {report.get('status')!r}, "
                            f"{len(corners)} corners")
        if report.get("spef_content_hash") != f"sha256:{spef_sha}":
            problems.append(f"{anchor}: the report's SPEF is not the committed decimator.spef")
        if vector["report_sha256"] != report_shas[anchor]:
            problems.append(f"{anchor}: power-decimator.json was not built from the committed report")
        block = activity["anchors"][anchor]
        for corner in corners:
            basis = corner.get("power_basis") or {}
            if (basis.get("activity_source") != "global" or basis.get("parasitics") != "spef_annotated"
                    or basis.get("activity") != block["activity"] or basis.get("duty") != block["duty"]):
                problems.append(f"{anchor}/{corner.get('corner')}: power_basis is {basis}")
            annotation = corner.get("spef_annotation") or {}
            if not annotation.get("annotation_complete") or not annotation.get("delay_changed"):
                problems.append(f"{anchor}/{corner.get('corner')}: SPEF annotation incomplete")
            if corner.get("timing_status") != "constrained":
                problems.append(f"{anchor}/{corner.get('corner')}: timing_status "
                                f"{corner.get('timing_status')!r}")
    for anchor, block in activity["anchors"].items():
        if block["mismatches"] or block["xwords"] or block["strobes"] != mv.N_WORDS \
                or block["clocks"] != mv.N_CLOCKS or block["unknown_events"]:
            problems.append(f"{anchor}: the bench did not pass on this vector")
    return problems


def klt_report_problems(report: dict, stamp: str | None) -> list[str]:
    """The producer gates: the pinned klt, and the pinned PDK where the report records one."""
    provenance = report.get("provenance") or {}
    problems = []
    if provenance.get("klt_version") != KLT_PIN:
        problems.append(f"klt {provenance.get('klt_version')!r} is not the pin {KLT_PIN}")
    if stamp is not None and (provenance.get("pdk") or {}).get("version") != stamp:
        problems.append(f"PDK {(provenance.get('pdk') or {}).get('version')!r} is not the pin")
    return problems


def run_klt(klt: list[str], args: list[str]) -> tuple[int, str, str]:
    result = subprocess.run([*klt, *args], cwd=REPO, text=True, capture_output=True)
    return result.returncode, result.stdout, result.stderr


def regenerate(klt: list[str]) -> int:
    anchors = mv.anchors()
    outputs = [mv.OUTPUT, ACTIVITY_REPORT, ACTIVITY_RECORD, POWER_RECORD]
    outputs += [p for a in anchors for p in (sta_request_path(a["id"]), sta_report_path(a["id"]))]
    taken = [rel(p) for p in outputs if p.exists()]
    if taken:
        print(f"run_power.py: REFUSE: evidence is append-only and {taken[0]} exists; "
              "nothing was launched", file=sys.stderr)
        return 1
    if not SPEF.exists():
        print("run_power.py: REFUSE: layout/digital/run_spef.py has not written decimator.spef",
              file=sys.stderr)
        return 1
    try:
        pdk_args = RUN_DRC.resolve_pdk(klt)
    except RUN_DRC.OffPin as exc:
        print(f"run_power.py: CANNOT VERIFY -- {exc}", file=sys.stderr)
        return 2
    root = pdk_args[-1]
    stamp = PDK_PIN["sources_stamp"]
    pdk = ["--pdk", PDK_PIN["variant"], "--pdk-root", root]

    mv.OUTPUT.write_text(mv.render(anchors))
    created = [mv.OUTPUT]
    code, out, err = run_klt(klt, ["functional-verification", rel(ACTIVITY_REQUEST), *pdk,
                                   "-o", rel(SCRATCH), "--format", "json"])
    report = parse(out)
    if code != 0 or report.get("status") != "pass":
        for path in created:
            path.unlink()
        print(f"run_power.py: the activity bench did not pass (klt exit {code}): {err[-600:]}",
              file=sys.stderr)
        return 1
    problems = klt_report_problems(report, None)
    sources = {s["path"]: s["sha256"] for s in report["environment"]["sources"]}
    for path in (rel(DIGITAL / "decimator_pnr.v"), rel(HERE / "power_tb.v"), rel(mv.OUTPUT)):
        if sources.get(path) != sha256(REPO / path):
            problems.append(f"{path}: the report's source digest is not the committed file's")
    verilog = pathlib.Path(root) / "libs.ref" / PDK_PIN["standard_cell_library"] / "verilog"
    external = {s["sha256"] for s in report["environment"]["sources"] if s["scope"] == "external"}
    for name in ("primitives.v", f"{PDK_PIN['standard_cell_library']}.v"):
        if (verilog / name).is_file() and sha256(verilog / name) not in external:
            problems.append(f"{name}: the run did not compile the pinned install's model")
    report_text = json.dumps(report, indent=1) + "\n"
    log = (REPO / report["environment"]["test_log"]["path"]).read_text()
    windows = list(zip([int(v) for v in re.findall(r"window_start=(\d+)", log)],
                       [int(v) for v in re.findall(r"window_end=(\d+)", log)]))
    try:
        trace = va.reduce_trace(VCD, windows)
        activity = build_activity(anchors, trace, log, sha256(VCD), sha256_text(report_text))
    except (OSError, ValueError, KeyError, IndexError) as exc:
        for path in created:
            path.unlink()
        print(f"run_power.py: the activity trace does not reduce: {exc!r}", file=sys.stderr)
        return 1
    if problems:
        for path in created:
            path.unlink()
        print("run_power.py: REFUSE: " + "; ".join(problems), file=sys.stderr)
        return 1

    reports, texts = {}, {}
    for entry in anchors:
        anchor = entry["id"]
        block = activity["anchors"][anchor]
        sta_request_path(anchor).write_text(json.dumps(
            sta_request(block["activity"], block["duty"]), indent=2) + "\n")
        created.append(sta_request_path(anchor))
        code, out, err = run_klt(klt, ["sta", rel(sta_request_path(anchor)), *pdk, "--format", "json"])
        reports[anchor] = parse(out)
        texts[sta_report_path(anchor)] = out
        if code != 0:
            print(f"run_power.py: klt sta on {anchor} exited {code}: {err[-600:]}", file=sys.stderr)
    shas = {a: sha256_text(texts[sta_report_path(a)]) for a in reports}
    power = build_power(anchors, activity, reports, shas)
    problems = [f"{a}: {p}" for a, r in reports.items() for p in klt_report_problems(r, stamp)]
    problems += record_problems(power, activity, reports, sha256(SPEF), shas)
    if problems:
        for path in created:
            path.unlink()
        print("run_power.py: REFUSE: " + "; ".join(problems), file=sys.stderr)
        return 1
    for path, text in texts.items():
        path.write_text(text)
    ACTIVITY_REPORT.write_text(report_text)
    ACTIVITY_RECORD.write_text(json.dumps(activity, indent=1) + "\n")
    POWER_RECORD.write_text(json.dumps(power, indent=1) + "\n")
    print(f"power-decimator.json: written; P_dig {power['summary']['worst_mw']['value']} mW worst at "
          f"{power['summary']['worst_mw']['liberty_corner']} under {power['summary']['worst_mw']['vector']}; "
          f"{power['summary']['reported']} of 45 DR-002 points reported, {power['summary']['miss']} misses")
    return 0


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def parse(out: str) -> dict:
    """A klt JSON envelope from its stdout; an error envelope or no envelope is `{}`."""
    try:
        report = json.loads(out)
    except ValueError:
        return {}
    return {} if "error" in report else report


def check(klt: list[str]) -> int:
    anchors = mv.anchors()
    needed = [ACTIVITY_REPORT, ACTIVITY_RECORD, POWER_RECORD, SPEF,
              *(p for a in anchors for p in (sta_request_path(a["id"]), sta_report_path(a["id"])))]
    missing = [rel(p) for p in needed if not p.exists()]
    if missing:
        print(f"run_power.py: {missing[0]} is missing", file=sys.stderr)
        return 1
    if mv.render(anchors) != mv.OUTPUT.read_text():
        print("run_power.py: decimator_power_vectors.v differs from its sources", file=sys.stderr)
        return 3
    try:
        pdk_args = RUN_DRC.resolve_pdk(klt)
    except RUN_DRC.OffPin as exc:
        print(f"run_power.py: CANNOT VERIFY -- {exc}", file=sys.stderr)
        return 2
    pdk = ["--pdk", PDK_PIN["variant"], "--pdk-root", pdk_args[-1]]
    checks = [("functional-verification", rel(ACTIVITY_REQUEST), "--check", rel(ACTIVITY_REPORT), *pdk)]
    checks += [("sta", rel(sta_request_path(a["id"])), "--check", rel(sta_report_path(a["id"])), *pdk)
               for a in anchors]
    drifted = False
    for args in checks:
        code, _, err = run_klt(klt, list(args))
        if code == 3:
            drifted = True
            print(f"run_power.py: {args[3]} drifted", file=sys.stderr)
        elif code != 0:
            print(f"run_power.py: {args[0]} --check exited {code}: {err[-400:]}", file=sys.stderr)
            return 1
    activity = json.loads(ACTIVITY_RECORD.read_text())
    power = json.loads(POWER_RECORD.read_text())
    reports = {a["id"]: json.loads(sta_report_path(a["id"]).read_text()) for a in anchors}
    problems = [f"{a}: {p}" for a, r in reports.items()
                for p in klt_report_problems(r, PDK_PIN["sources_stamp"])]
    problems += record_problems(power, activity, reports, sha256(SPEF),
                                {a: sha256(sta_report_path(a)) for a in reports})
    if activity["bench"]["report_sha256"] != sha256(ACTIVITY_REPORT):
        problems.append("activity-decimator.json was not built from the committed report")
    if problems:
        print("run_power.py: DRIFT: " + "; ".join(problems), file=sys.stderr)
        return 3
    print(f"run_power.py: the committed power evidence binds ({len(anchors)} vectors, "
          f"{len(power['liberty_corners'])} corners, 45 DR-002 points)")
    return 3 if drifted else 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true", help="verify the committed evidence; run nothing")
    a = ap.parse_args()
    try:
        klt = RUN_DRC.pinned_klt()
    except RUN_DRC.CannotVerify as exc:
        print(f"run_power.py: CANNOT VERIFY -- {exc}", file=sys.stderr)
        return 2
    return check(klt) if a.check else regenerate(klt)


if __name__ == "__main__":
    sys.exit(main())
