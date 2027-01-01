#!/usr/bin/env python3
"""Parasitic-annotated STA of the routed decimator (T1 item 5, digital; issue #35).

    python3 layout/digital/run_spef.py            # klt extract (about 24 minutes), then klt sta
    python3 layout/digital/run_spef.py --check    # the committed evidence still binds; no engine run

`klt extract --parasitics --spef` (spef_request.json) over
layout/digital/decimator.gds, the standard cells abstracted and every routed
net named and connected from decimator.def, writes decimator.spef: the deck's
lumped R/C per routed net, vertical-overlap coupling included, cell interiors
excluded. `klt sta` (sta_spef_request.json) then times the routed DEF with that
SPEF at the ten declared liberty corners, propagated clock, and writes
sta-spef-decimator.report.json -- the request of sta-decimator.report.json
plus `spef`, so the two reports differ in parasitics alone.

Evidence is append-only: the run refuses before it launches anything if any
output exists, and writes nothing unless every gate passes. It refuses a klt
that is not the .github/klt-version pin, the klayout that klt was not tested
with, and a PDK whose stamp differs from sim/pdk.json.

Exit codes: 0 the report was written, or the committed one still binds; 1 a
refused or failed run; 2 the pinned klt or the pinned PDK cannot be resolved
here; 3 the committed evidence drifted (`--check`).
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import importlib.util
import json
import os
import pathlib
import re
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parents[1]

if __name__ == "__main__":
    sys.path.insert(0, str(REPO / "scripts"))
    import artifacts
    # The previous report is evidence for --check, but an output of a new run.
    inputs = [artifacts.DIGITAL, artifacts.DEF]
    if "--check" in sys.argv:
        inputs.append(artifacts.EXTRACT)
    artifacts.driver(__file__, inputs,
                     append=("decimator.spef", "spef-decimator.report.json.gz", "sta-spef-decimator.report.json"))

EXTRACT_REQUEST = HERE / "spef_request.json"
EXTRACT_REPORT = HERE / "spef-decimator.report.json.gz"
STA_REQUEST = HERE / "sta_spef_request.json"
STA_REPORT = HERE / "sta-spef-decimator.report.json"
SPEF = HERE / "decimator.spef"
GDS = HERE / "decimator.gds"
DEF = HERE / "decimator.def"
BASELINE = HERE / "sta-decimator.report.json"
KLT_PIN = (REPO / ".github/klt-version").read_text().strip()
PDK_PIN = json.loads((REPO / "sim/pdk.json").read_text())


def _load_run_drc():
    spec = importlib.util.spec_from_file_location("run_drc_for_spef", HERE.parent / "run_drc.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


RUN_DRC = _load_run_drc()


def sha256(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def producer_problems(report: dict) -> list[str]:
    """The gates every klt report here owes: the pinned klt and the pinned PDK."""
    provenance = report.get("provenance") or {}
    pdk = provenance.get("pdk") or {}
    problems = []
    if provenance.get("klt_version") != KLT_PIN:
        problems.append(f"klt {provenance.get('klt_version')!r} is not the pin {KLT_PIN}")
    if pdk.get("version") != PDK_PIN["sources_stamp"]:
        problems.append(f"PDK {pdk.get('version')!r} is not the pin")
    return problems


def extract_problems(report: dict) -> list[str]:
    """Why a `klt extract` report is not admitted as the SPEF's evidence."""
    problems = producer_problems(report)
    provenance = report.get("provenance") or {}
    parasitics = report.get("parasitics") or {}
    integrity = parasitics.get("integrity") or {}
    if report.get("status") != "extracted":
        problems.append(f"status is {report.get('status')!r}")
    if provenance.get("klayout_version_mismatch") is not False:
        problems.append(f"klayout_version_mismatch is {provenance.get('klayout_version_mismatch')!r}")
    if (provenance.get("input") or {}).get("content_hash") != f"sha256:{sha256(GDS)}":
        problems.append("the extracted layout is not the committed decimator.gds")
    if integrity.get("nets_with_findings") != 0 or integrity.get("nets_checked") != parasitics.get("r_count"):
        problems.append(f"parasitic integrity: {integrity}")
    if len(parasitics.get("nets") or []) != parasitics.get("r_count") \
            or parasitics.get("c_count") != parasitics.get("r_count"):
        problems.append("the parasitic net list and its R and C counts disagree")
    if (report.get("def_pin_promotion") or {}).get("findings") != []:
        problems.append(f"def_pin_promotion: {report.get('def_pin_promotion')}")
    pins = def_pins(DEF.read_text())
    if sorted(report.get("def_pins") or []) != pins or report.get("pin_count") != len(pins):
        problems.append("the report's pins are not the DEF's PINS section")
    if report.get("dead_metal_omitted") is not True or (parasitics.get("report_shape")) != "slim":
        problems.append("the report is not the slim, dead-metal-omitted shape")
    return problems


def def_pins(text: str) -> list[str]:
    """The pin names of a DEF's PINS section, sorted."""
    return sorted(m.group(1).replace("\\[", "[").replace("\\]", "]")
                  for m in re.finditer(r"^\s*-\s+(\S+)\s+\+\s+NET\b", text, re.M))


def spef_problems(text: str, report: dict) -> list[str]:
    """Why the committed SPEF is not the one the extract report describes."""
    ports = re.search(r"^\*PORTS\n(.*?)^\*", text, re.M | re.S)
    names = [] if ports is None else [line.split()[0].replace("\\", "")
                                       for line in ports[1].splitlines() if line.strip()]
    routed = [n for n in (entry["net"] for entry in report["parasitics"]["nets"]) if not n.startswith("\\$")]
    problems = []
    if sorted(names) != sorted(report["def_pins"]):
        problems.append("the SPEF's *PORTS are not the DEF's pins")
    if len(re.findall(r"^\*D_NET ", text, re.M)) != len(routed):
        problems.append("the SPEF's *D_NET count is not the report's named parasitic nets")
    if re.search(r"^\*D_NET \\\$\d+", text, re.M):
        problems.append("the SPEF names an anonymous net")
    return problems


def sta_input_problems(
    report: dict, declared_corners: list[str], spef_sha: str
) -> list[str]:
    """Check the STA producer, run status, ordered corners and timed DEF/SPEF."""
    problems = producer_problems(report)
    provenance = report.get("provenance") or {}
    corners = report.get("corners") or []
    if report.get("status") != "ok":
        problems.append(f"status is {report.get('status')!r}")
    if [c.get("corner") for c in corners] != declared_corners:
        problems.append("the corners are not the declared ten, in order")
    if report.get("spef_content_hash") != f"sha256:{spef_sha}":
        problems.append("the report's SPEF is not the committed decimator.spef")
    if (provenance.get("input") or {}).get("content_hash") != f"sha256:{sha256(DEF)}":
        problems.append("the timed DEF is not the committed decimator.def")
    return problems


def sta_problems(report: dict, spef_sha: str) -> list[str]:
    """Why a `klt sta` report is not admitted as the parasitic-annotated STA."""
    declared = json.loads(STA_REQUEST.read_text())["pdk"]["corners"]
    problems = sta_input_problems(report, declared, spef_sha)
    if report.get("geometry_source") != "routed" or report.get("clock_mode") != "propagated":
        problems.append(f"geometry_source {report.get('geometry_source')!r}, "
                        f"clock_mode {report.get('clock_mode')!r}")
    for corner in report.get("corners") or []:
        name = corner.get("corner")
        annotation = corner.get("spef_annotation") or {}
        if not annotation.get("annotation_complete") or not annotation.get("delay_changed"):
            problems.append(f"{name}: SPEF annotation {annotation.get('annotation_complete')}/"
                            f"{annotation.get('delay_changed')}")
        if annotation.get("reader_warning_count") != 0:
            problems.append(f"{name}: {annotation.get('reader_warning_count')} SPEF reader warnings")
        if corner.get("timing_status") != "constrained":
            problems.append(f"{name}: timing_status {corner.get('timing_status')!r}")
        if (corner.get("power_basis") or {}).get("parasitics") != "spef_annotated":
            problems.append(f"{name}: power_basis is {corner.get('power_basis')}")
        electrical = corner.get("electrical_checks") or {}
        if electrical.get("parasitics_source") != "spef":
            problems.append(f"{name}: electrical checks are not against the SPEF")
        for check in ("max_transition", "max_capacitance"):
            if (electrical.get(check) or {}).get("coverage") != "checked":
                problems.append(f"{name}: {check} coverage is not checked")
    return problems


def scrub(text: str) -> str:
    """The extract report with its one producing-checkout path made repo-relative.

    klt writes `spef_path` as the absolute path it resolved; every other
    input is a `{path, scope}` envelope. The checkout's root becomes the
    repo-relative spelling, and anything else absolute refuses.
    """
    root = str(REPO.resolve())
    if text.count(root + "/") != 1:
        raise ValueError(f"expected exactly one producing-checkout path, found {text.count(root + '/')}")
    text = text.replace(root + "/", "")
    report = json.loads(text)
    if report["spef_path"] != SPEF.resolve().relative_to(REPO.resolve()).as_posix():
        raise ValueError(f"spef_path is {report['spef_path']!r}, not the SPEF's repo-relative path")
    if "/home/" in text or root in text:
        raise ValueError("the report still carries an absolute host path")
    return text


def timing_deltas(baseline: dict, spef: dict) -> list[dict]:
    """Per corner: the parasitic-annotated figures beside the no-SPEF report's."""
    base = {c["corner"]: c for c in baseline["corners"]}
    rows = []
    for corner in spef["corners"]:
        old = base[corner["corner"]]
        rows.append({
            "corner": corner["corner"],
            "setup_slack_ns": corner["worst_slack_ns"],
            "hold_slack_ns": corner["worst_hold_slack_ns"],
            "fmax_mhz": corner["fmax_mhz"],
            "power_mw": corner["estimated_power_mw"],
            "setup_delta_ns": round(corner["worst_slack_ns"] - old["worst_slack_ns"], 6),
            "hold_delta_ns": round(corner["worst_hold_slack_ns"] - old["worst_hold_slack_ns"], 6),
            "fmax_delta_mhz": round(corner["fmax_mhz"] - old["fmax_mhz"], 4),
            "fmax_loss_pct": 100 * (old["fmax_mhz"] - corner["fmax_mhz"]) / old["fmax_mhz"],
            "power_delta_pct": round(100 * (corner["estimated_power_mw"] / old["estimated_power_mw"] - 1), 3),
            "clock_latency_ns": corner["clock_propagation"]["max_network_latency_ns"],
        })
    return rows


def parse(out: str) -> dict:
    try:
        report = json.loads(out)
    except ValueError:
        return {}
    return {} if "error" in report else report


def run_klt(klt: list[str], args: list[str], *, cwd: pathlib.Path, env: dict | None = None):
    result = subprocess.run([*klt, *args], cwd=cwd, text=True, capture_output=True,
                            env={**os.environ, **(env or {})})
    return result.returncode, result.stdout, result.stderr


def pdk_root(klt: list[str]) -> str:
    return RUN_DRC.resolve_pdk(klt)[-1]


def regenerate(klt: list[str]) -> int:
    taken = [p.name for p in (SPEF, EXTRACT_REPORT, STA_REPORT) if p.exists()]
    if taken:
        print(f"run_spef.py: REFUSE: evidence is append-only and {taken[0]} exists; "
              "nothing was launched", file=sys.stderr)
        return 1
    try:
        root = pdk_root(klt)
    except RUN_DRC.OffPin as exc:
        print(f"run_spef.py: CANNOT VERIFY -- {exc}", file=sys.stderr)
        return 2
    code, out, err = run_klt(klt, ["extract", EXTRACT_REQUEST.name, "--format", "json"],
                             cwd=HERE, env={"PDK_ROOT": root})
    report = parse(out)
    problems = extract_problems(report) if report else [f"klt extract exited {code}: {err[-500:]}"]
    if not problems:
        try:
            text = scrub(out)
            problems = spef_problems(SPEF.read_text(), report)
        except (ValueError, OSError) as exc:
            problems = [f"the SPEF does not match its report: {exc}"]
    if problems:
        SPEF.unlink(missing_ok=True)
        print("run_spef.py: REFUSE: " + "; ".join(problems), file=sys.stderr)
        return 1
    code, out, err = run_klt(klt, ["sta", str(STA_REQUEST), "--pdk", PDK_PIN["variant"],
                                   "--pdk-root", root, "--format", "json"], cwd=REPO)
    sta = parse(out)
    problems = sta_problems(sta, sha256(SPEF)) if sta else [f"klt sta exited {code}: {err[-500:]}"]
    if problems:
        SPEF.unlink(missing_ok=True)
        print("run_spef.py: REFUSE: " + "; ".join(problems), file=sys.stderr)
        return 1
    EXTRACT_REPORT.write_bytes(gzip.compress(text.encode(), mtime=0))
    STA_REPORT.write_text(out)
    worst = min(sta["corners"], key=lambda c: c["worst_slack_ns"])
    print(f"sta-spef-decimator.report.json: written; worst setup {worst['worst_slack_ns']} ns at "
          f"{worst['corner']}")
    return 0


def check(klt: list[str]) -> int:
    missing = [p.name for p in (SPEF, EXTRACT_REPORT, STA_REPORT) if not p.exists()]
    if missing:
        print(f"run_spef.py: {missing[0]} is missing", file=sys.stderr)
        return 1
    try:
        root = pdk_root(klt)
    except RUN_DRC.OffPin as exc:
        print(f"run_spef.py: CANNOT VERIFY -- {exc}", file=sys.stderr)
        return 2
    drifted = False
    for args in (["extract", "--check", EXTRACT_REPORT.name],
                 ["sta", str(STA_REQUEST), "--check", str(STA_REPORT),
                  "--pdk", PDK_PIN["variant"], "--pdk-root", root]):
        code, _, err = run_klt(klt, args, cwd=HERE)
        if code == 3:
            drifted = True
            print(f"run_spef.py: {args[0]} report drifted", file=sys.stderr)
        elif code != 0:
            print(f"run_spef.py: klt {args[0]} --check exited {code}: {err[-400:]}", file=sys.stderr)
            return 1
    extract = json.loads(gzip.decompress(EXTRACT_REPORT.read_bytes()))
    sta = json.loads(STA_REPORT.read_text())
    problems = extract_problems(extract) + sta_problems(sta, sha256(SPEF))
    problems += spef_problems(SPEF.read_text(), extract)
    if problems:
        print("run_spef.py: DRIFT: " + "; ".join(problems), file=sys.stderr)
        return 3
    print("run_spef.py: the committed SPEF evidence binds")
    return 3 if drifted else 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    ap.add_argument("--check", action="store_true", help="verify the committed evidence; run nothing")
    a = ap.parse_args()
    try:
        klt = RUN_DRC.pinned_klt()
    except RUN_DRC.CannotVerify as exc:
        print(f"run_spef.py: CANNOT VERIFY -- {exc}", file=sys.stderr)
        return 2
    return check(klt) if a.check else regenerate(klt)


if __name__ == "__main__":
    sys.exit(main())
