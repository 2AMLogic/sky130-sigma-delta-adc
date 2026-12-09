#!/usr/bin/env python3
"""`klt drc` evidence for T1 item 3 in both partitions (issue #31).

    python3 layout/run_drc.py                 # regenerate: new, timestamped reports
    python3 layout/run_drc.py --top           # only the assembled top: one new report
    python3 layout/run_drc.py --native        # ... and the native-deck diagnostic
    python3 layout/run_drc.py --check         # the gates on the committed evidence, then
                                              # klt drc --check on each committed report
    python3 layout/run_drc.py --rerun         # --check with a full deck re-run against each report
    python3 layout/run_drc.py --verify        # the gates on the committed JSON alone: no klt, no PDK
    python3 layout/run_drc.py --list-reports  # the committed reports, one per line (scripts/check-ci.sh)

Analog partition: `layout/analog/modulator.gds` under the sky130 curated deck with
`layout/analog/drc_waivers.json` (DR-014), plus the vendored comparator alone, unwaived,
under the same deck: the proof that every waived marker is that cell's own, at the same
rule and place. The `--native` diagnostic runs the PDK's own deck on the bare cell too;
it supports the waiver justifications and is cited by nothing. Digital partition:
`layout/digital/decimator.gds`, no waivers. Assembled top: `layout/top/adc_top.gds` under
the same deck and the same waiver file; the vendored comparator's markers are in that stream
too, and the gate proves them against the same bare-cell report, moved to where the top
places the modulator.

Reports are append-only. A regeneration writes new files named by the UTC second it ran
and replaces nothing; `manifests/sky130-sigma-delta-adc.json` names the current ones, and
`--check`/`--verify` read the paths from there.

Exit 0 clean and consistent, 1 a gate failed, 2 the pinned klt or the pinned PDK cannot be
resolved, 3 a committed report drifted (`klt drc --check`'s own code).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import NamedTuple

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent
MANIFEST = "manifests/sky130-sigma-delta-adc.json"
PIN_FILE = ".github/klt-version"
PDK_PIN = "sim/pdk.json"
WAIVERS = "layout/analog/drc_waivers.json"
ROUTE_SUMMARY = "layout/analog/route-summary.json"
DECK = "sky130"

#: The vendored comparator: its stream, its top cell, and where the assembly places it.
COMPARATOR = "layout/analog/comparator/comparator.gds"
COMPARATOR_TOP = "gen_compose_0"
VENDORED_INSTANCE = "xcmp"
#: `source_path[0]` of every marker inside the placed comparator, except one whose
#: derived polygon reaches past the placed bounding box (DR-014).
VENDORED_CELL = "xcmp__gen_compose_0"

COVERAGE_FIELDS = ("layers_in_stream_without_rules", "rules_skipped", "deck_scope")
#: Curated rule id -> the PDK-native rule id that reports the same markers.
NATIVE_CORROBORATED = {
    "met1.enclosing_adjacent.via.1": "via1.5a",
    "met2.enclosing_adjacent.via.1": "m2.5",
}
WAIVER_KEYS = {"cell", "rule", "justification"}
GLOB_CHARS = set("*?[")
STAMP = re.compile(r"-(\d{8}T\d{6}Z)\.report\.json$")


class CannotVerify(RuntimeError):
    """The pinned klt cannot be resolved on this host."""


class OffPin(RuntimeError):
    """The PDK klt resolved is not the one `sim/pdk.json` pins."""


class Target(NamedTuple):
    """One partition's DRC run: its manifest key is `3.<partition>`."""

    partition: str
    layout: str
    top: str
    stem: str

    @property
    def key(self) -> str:
        return f"3.{self.partition}"


ANALOG = Target("analog", "layout/analog/modulator.gds", "modulator", "modulator")
DIGITAL = Target("digital", "layout/digital/decimator.gds", "decimator", "decimator")
TARGETS = (ANALOG, DIGITAL)
#: The assembled top (issue #31): the same deck and the same DR-014 waiver, since the
#: vendored comparator's markers are in that stream too. `klt signoff` has no row for
#: it, so the manifest cites it under `3.top` for this script and the reader only.
TOP = Target("top", "layout/top/adc_top.gds", "adc_top", "adc_top")
TOP_ASSEMBLY = "layout/top/assembly.json"


# --- which files are the evidence --------------------------------------------------
def load(root: Path, rel: str):
    return json.loads((root / rel).read_text(encoding="utf-8"))


def cited(key: str, manifest: dict) -> str:
    """The file a manifest evidence entry names."""
    entry = manifest["evidence"][key]
    return entry["file"] if isinstance(entry, dict) else entry


def timestamp_of(report: str) -> str:
    """The UTC stamp in a report's name; a report without one is not this flow's."""
    found = STAMP.search(report)
    if not found:
        raise ValueError(f"not a timestamped DRC report: {report}")
    return found.group(1)


def bare_report(assembly: str) -> str:
    """The bare-cell report written by the run that wrote `assembly`."""
    return f"layout/analog/drc-comparator-{timestamp_of(assembly)}.report.json"


def native_report(assembly: str) -> str:
    """The native-deck diagnostic of the run that wrote `assembly`, when it wrote one."""
    return f"layout/analog/drc-comparator-native-{timestamp_of(assembly)}.report.json"


def committed_reports(root: Path = REPO_ROOT) -> tuple[str, ...]:
    """The item-3 reports the manifest's citations lead to, analog first."""
    manifest = load(root, MANIFEST)
    assembly = cited(ANALOG.key, manifest)
    reports = (assembly, bare_report(assembly), cited(DIGITAL.key, manifest))
    if TOP.key in manifest["evidence"]:
        reports += (cited(TOP.key, manifest),)
    return reports


def sha256_file(path: Path) -> str:
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


def klt_pin(root: Path = REPO_ROOT) -> str:
    return (root / PIN_FILE).read_text(encoding="utf-8").strip()


# --- the gates ----------------------------------------------------------------------
def provenance(report: dict) -> dict:
    return report.get("provenance") or {}


def coverage(report: dict) -> dict:
    return report.get("coverage") or {}


def disclosed(report: dict) -> dict:
    """The claim's enumeration of a report's coverage: its three fields, verbatim."""
    cov = coverage(report)
    return {field: cov.get(field) for field in COVERAGE_FIELDS}


def report_problems(report: dict, pin: str, pdk_stamp: str, *, waived: bool) -> list[str]:
    """Why a `klt drc` envelope is not clean, complete evidence an item-3 claim can cite.

    `waived` says whether the run is expected to have applied a waiver file.
    """
    problems = []
    if report.get("status") != "clean":
        problems.append(f"status is {report.get('status')!r}")
    if report.get("violations") != [] or report.get("violation_count") != 0:
        problems.append(f"{report.get('violation_count')} unwaived violation(s)")
    errors = (report.get("metrics") or {}).get("drc__error__count")
    if errors != 0:
        problems.append(f"metrics.drc__error__count is {errors!r}")
    if report.get("violations_truncated"):
        problems.append("violations are truncated (--max-violations)")
    cov = coverage(report)
    if cov.get("nothing_checked"):
        problems.append("nothing was checked")
    if cov.get("skipped"):
        problems.append(f"{len(cov['skipped'])} rule(s) skipped for an absent input layer")
    applied = "waived_count" in report
    if applied and not waived:
        problems.append("a waiver file was applied")
    if waived and not applied:
        problems.append("no waiver file was applied")
    prov = provenance(report)
    if prov.get("klt_version") != pin:
        problems.append(f"produced by klt {prov.get('klt_version')}, the pin is {pin}")
    if prov.get("klayout_version_mismatch"):
        problems.append(f"ran on klayout {prov.get('klayout_version')}, not the tested one")
    if (prov.get("deck") or {}).get("released") is not True:
        problems.append(f"the deck is not a released build: {prov.get('deck')!r}")
    if (prov.get("pdk") or {}).get("version") != pdk_stamp:
        problems.append(f"the PDK is {(prov.get('pdk') or {}).get('version')!r}, "
                        f"the pin is {pdk_stamp!r}")
    return problems


def bare_problems(bare: dict, assembly: dict, comparator_hash: str) -> list[str]:
    """Why a bare-cell report does not prove the assembly's waived markers."""
    problems = []
    if bare.get("status") != "violations":
        problems.append(f"status is {bare.get('status')!r}, not 'violations'")
    if bare.get("violation_count") != len(bare.get("violations") or []):
        problems.append("violation_count disagrees with violations[]")
    if bare.get("violations_truncated"):
        problems.append("violations are truncated (--max-violations)")
    if coverage(bare).get("nothing_checked"):
        problems.append("nothing was checked")
    if provenance(bare).get("input", {}).get("content_hash") != comparator_hash:
        problems.append("it did not check the committed comparator stream")
    for field in ("klt_version", "deck", "klayout_version"):
        if provenance(bare).get(field) != provenance(assembly).get(field):
            problems.append(f"{field} differs from the assembly report's")
    if bare.get("rule_counts") != assembly.get("waived_rule_counts"):
        problems.append("its rule_counts differ from the assembly's waived_rule_counts")
    return problems


def bbox(marker: dict) -> tuple:
    box = marker["bbox"]
    return (box["left"], box["bottom"], box["right"], box["top"])


def touches(marker: dict, rect_um: dict, dbu_um: float) -> bool:
    """Whether a marker's bbox meets a rectangle given in um."""
    left, bottom, right, top = (round(value / dbu_um) for value in
                                (rect_um["x0"], rect_um["y0"], rect_um["x1"], rect_um["y1"]))
    box = marker["bbox"]
    return not (box["right"] < left or box["left"] > right
                or box["top"] < bottom or box["bottom"] > top)


def waiver_problems(assembly: dict, bare: dict, waiver_doc: dict, waiver_hash: str,
                    placed_cell: dict, dbu_um: float) -> list[str]:
    """Why the analog assembly's waived-clean report does not prove what it claims.

    It claims that every waived marker is the vendored cell's own, at the same rule and
    place, and that the waiver file reaches nothing else.
    """
    problems = []
    if provenance(assembly).get("waivers") != {"file": WAIVERS, "content_hash": waiver_hash}:
        problems.append(f"provenance.waivers is {provenance(assembly).get('waivers')!r}, "
                        f"not the committed {WAIVERS}")
    declared = set()
    entries = waiver_doc.get("waivers") if isinstance(waiver_doc, dict) else None
    for entry in entries or []:
        if not isinstance(entry, dict) or set(entry) != WAIVER_KEYS or not all(
                isinstance(value, str) and value.strip() for value in entry.values()):
            problems.append(f"a waiver entry is not three non-blank strings "
                            f"(cell, rule, justification): {entry!r}")
            continue
        if set(entry["rule"]) & GLOB_CHARS:
            problems.append(f"the {entry['cell']} waiver for {entry['rule']} is a glob, "
                            "not one rule id")
        pair = (entry["cell"], entry["rule"])
        if pair in declared:
            problems.append(f"duplicate waiver {pair[0]} {pair[1]}")
        declared.add(pair)
    if not declared:
        return problems + ["the waiver file waives nothing"]

    waived = assembly.get("waived") or []
    if assembly.get("waived_count") != len(waived):
        problems.append("waived_count disagrees with waived[]")
    if assembly.get("waived_rule_counts") != dict(sorted(Counter(m["rule"] for m in waived).items())):
        problems.append("waived_rule_counts disagrees with waived[]")
    unused = assembly.get("unused_waivers") or []
    if unused:
        problems.append(f"{len(unused)} waiver(s) matched no marker: {unused!r}")
    rollup = assembly.get("source_cell_rollup") or []
    exercised = {(row["source_cell"], row["rule"]) for row in rollup if row.get("waived_count")}
    if exercised != declared:
        problems.append("the waiver file and the waived markers do not name the same "
                        f"(cell, rule) pairs: {sorted(exercised ^ declared)!r}")

    origin = placed_cell["origin_um"]
    dx, dy = round(origin["x"] / dbu_um), round(origin["y"] / dbu_um)

    def moved(marker: dict) -> tuple:
        """A bare-cell marker, moved to where the assembly places the cell."""
        left, bottom, right, top = bbox(marker)
        return (marker["rule"], left + dx, bottom + dy, right + dx, top + dy)

    own = Counter(moved(marker) for marker in bare.get("violations") or [])
    got = Counter((marker["rule"], *bbox(marker)) for marker in waived)
    if own != got:
        problems.append(f"the waived markers are not the bare cell's violations at the "
                        f"same rule and place: {sum((own - got).values())} bare-only, "
                        f"{sum((got - own).values())} waived-only")
    for marker in waived:
        if ((marker.get("source_path") or [None])[0] != VENDORED_CELL
                and not touches(marker, placed_cell["bbox_um"], dbu_um)):
            problems.append(f"a waived {marker['rule']} marker at {bbox(marker)} lies "
                            "outside the placed comparator")
    return problems


def native_problems(bare: dict, native: dict) -> list[str]:
    """Why a native-deck diagnostic does not support the waiver justifications."""
    problems = []
    if native.get("engine") != "klayout":
        problems.append(f"engine is {native.get('engine')!r}, not the PDK-native deck")
    if native.get("violations_truncated"):
        problems.append("violations are truncated (--max-violations)")
    if (provenance(native).get("input") or {}).get("content_hash") != \
            (provenance(bare).get("input") or {}).get("content_hash"):
        problems.append("it did not check the stream the bare-cell report checked")
    for curated, native_id in NATIVE_CORROBORATED.items():
        ours = Counter(bbox(m) for m in bare.get("violations") or [] if m["rule"] == curated)
        theirs = Counter(bbox(m) for m in native.get("violations") or [] if m["rule"] == native_id)
        if ours != theirs:
            problems.append(f"the native deck's {native_id} markers are not the curated "
                            f"{curated} markers: {sum(theirs.values())} against {sum(ours.values())}")
    return problems


def placed_in_top(placed_cell: dict, assembly: dict) -> dict:
    """The comparator's placement in the modulator's frame, moved into the top's frame."""
    placement = assembly["placement"]["modulator"]
    if placement["orientation"] != "none":
        raise ValueError(f"the modulator is placed {placement['orientation']!r} in the top; "
                         "the waiver gate only moves an unrotated placement")
    dx, dy = placement["origin"]
    box = placed_cell["bbox_um"]
    return {"origin_um": {"x": placed_cell["origin_um"]["x"] + dx,
                          "y": placed_cell["origin_um"]["y"] + dy},
            "bbox_um": {"x0": box["x0"] + dx, "y0": box["y0"] + dy,
                        "x1": box["x1"] + dx, "y1": box["y1"] + dy}}


def top_problems(root: Path, manifest: dict, pin: str, pdk_stamp: str,
                 bare: dict, assembly: dict, comparator_hash: str) -> list[str]:
    """Why the cited assembled-top report is not clean, waived-clean evidence."""
    rel = cited(TOP.key, manifest)
    if not (root / rel).is_file():
        return [f"cited evidence is missing: {rel}"]
    top = load(root, rel)
    problems = [f"{TOP.key} {rel}: {problem}"
                for problem in report_problems(top, pin, pdk_stamp, waived=True)]
    entry = manifest["evidence"][TOP.key]
    entry = entry if isinstance(entry, dict) else {}
    if entry.get("content_hash") != provenance(top).get("input", {}).get("content_hash"):
        problems.append(f"{TOP.key}: the manifest pin is not the report's input content hash")
    if provenance(top).get("input", {}).get("content_hash") != sha256_file(root / TOP.layout):
        problems.append(f"{TOP.key}: the report did not check the committed {TOP.layout}")
    if entry.get("coverage_disclosed") != disclosed(top):
        problems.append(f"{TOP.key}: coverage_disclosed is not the report's own coverage block")
    placed = placed_in_top(load(root, ROUTE_SUMMARY)["cells"][VENDORED_INSTANCE],
                           load(root, TOP_ASSEMBLY))
    problems += [f"{TOP.key} {rel}: {problem}" for problem in waiver_problems(
        top, bare, load(root, WAIVERS), sha256_file(root / WAIVERS), placed, top["dbu_um"])]
    problems += [f"{rel}: {problem}" for problem in bare_problems(bare, top, comparator_hash)]
    if provenance(top).get("deck", {}).get("content_hash") != \
            provenance(assembly).get("deck", {}).get("content_hash"):
        problems.append(f"{TOP.key}: the deck differs from the analog report's")
    return problems


def evidence_problems(root: Path = REPO_ROOT) -> list[str]:
    """Why the committed item-3 evidence does not hold together, as plain strings."""
    root = Path(root)
    manifest = load(root, MANIFEST)
    pin = klt_pin(root)
    pdk = load(root, PDK_PIN)
    assembly_rel = cited(ANALOG.key, manifest)
    digital_rel = cited(DIGITAL.key, manifest)
    bare_rel = bare_report(assembly_rel)
    native_rel = native_report(assembly_rel)
    missing = [rel for rel in (assembly_rel, bare_rel, digital_rel) if not (root / rel).is_file()]
    if missing:
        return [f"cited evidence is missing: {name}" for name in missing]
    assembly = load(root, assembly_rel)
    bare = load(root, bare_rel)
    digital = load(root, digital_rel)

    problems = [f"{ANALOG.key} {assembly_rel}: {problem}" for problem in report_problems(
        assembly, pin, pdk["sources_stamp"], waived=True)]
    problems += [f"digital {digital_rel}: {problem}" for problem in report_problems(
        digital, pin, pdk["sources_stamp"], waived=False)]
    for key, report, rel in ((ANALOG.key, assembly, assembly_rel), (DIGITAL.key, digital, digital_rel)):
        entry = manifest["evidence"].get(key)
        entry = entry if isinstance(entry, dict) else {}
        if entry.get("content_hash") != provenance(report).get("input", {}).get("content_hash"):
            problems.append(f"{key}: the manifest pin is not the report's input content hash")
        if entry.get("coverage_disclosed") != disclosed(report):
            problems.append(f"{key}: coverage_disclosed is not the report's own coverage block")
    problems += [f"{bare_rel}: {problem}" for problem in bare_problems(
        bare, assembly, sha256_file(root / COMPARATOR))]
    cells = load(root, ROUTE_SUMMARY)["cells"]
    problems += [f"{ANALOG.key} {assembly_rel}: {problem}" for problem in waiver_problems(
        assembly, bare, load(root, WAIVERS), sha256_file(root / WAIVERS),
        cells[VENDORED_INSTANCE], assembly["dbu_um"])]
    decks = {provenance(report).get("deck", {}).get("content_hash")
             for report in (assembly, bare, digital)}
    if len(decks) != 1:
        problems.append(f"the reports name {len(decks)} different decks: {sorted(decks)!r}")
    if manifest.get("require_coverage_disclosure") is not True:
        problems.append("the manifest does not switch on require_coverage_disclosure")
    if TOP.key in manifest["evidence"]:
        problems += top_problems(root, manifest, pin, pdk["sources_stamp"], bare, assembly,
                                 sha256_file(root / COMPARATOR))
    if (root / native_rel).is_file():
        problems += [f"{native_rel}: {problem}" for problem in native_problems(
            bare, load(root, native_rel))]
    return problems


# --- klt and the PDK ----------------------------------------------------------------
def pinned_klt(explicit: str | None = None) -> list[str]:
    """The klt of `.github/klt-version`: the PATH `klt` when it reports exactly that
    version, else `uvx --from` the pin, with the klayout that klt was tested with."""
    if explicit:
        return [explicit]
    pin = klt_pin()
    on_path = shutil.which("klt")
    if on_path:
        try:
            version = subprocess.run([on_path, "--version"], capture_output=True,
                                     text=True).stdout.strip()
        except OSError:
            version = ""
        if version == f"klt {pin}":
            return [on_path]
    uvx = shutil.which("uvx")
    if uvx is None:
        raise CannotVerify(f"no klt matching the pin ({pin}) on PATH and uvx is not "
                           "available; see scripts/check-ci.sh")
    base = [uvx, "--from", f"klayout-tools=={pin}"]
    try:
        info = subprocess.run([*base, "klt", "version", "--format", "json"],
                              capture_output=True, text=True, check=True)
        tested = json.loads(info.stdout)["klayout_version_expected"]
    except (OSError, subprocess.CalledProcessError, KeyError, ValueError) as exc:
        raise CannotVerify(f"cannot read the klayout klt {pin} was tested with: {exc}") from exc
    return [*base, "--with", f"klayout=={tested}", "klt"]


def drc(klt: list[str], layout: str, top: str, *extra: str) -> dict:
    """One `klt drc` from the repository root; the report, or why there is none."""
    result = subprocess.run([*klt, "drc", layout, "--deck", DECK, "--top", top, *extra,
                             "--format", "json"], cwd=REPO_ROOT, text=True, capture_output=True)
    sys.stderr.write(result.stderr[-2000:])
    try:
        return json.loads(result.stdout)
    except ValueError:
        return {"error": result.stdout[-500:] or result.stderr[-500:]}


def resolve_pdk(klt: list[str]) -> list[str]:
    """The `--pdk`/`--pdk-root` arguments for the pinned PDK, or an OffPin error."""
    pdk = json.loads((REPO_ROOT / PDK_PIN).read_text(encoding="utf-8"))
    result = subprocess.run([*klt, "pdk", "find", "--pdk", pdk["variant"], "--format", "json"],
                            cwd=REPO_ROOT, text=True, capture_output=True)
    try:
        found = json.loads(result.stdout)
    except ValueError:
        found = {}
    if not isinstance(found, dict) or "root" not in found:
        raise OffPin(f"klt pdk find resolved no {pdk['variant']} install: "
                     f"{(found.get('error') or result.stderr[-300:] or result.stdout[-300:])!r}")
    if found.get("version") != pdk["sources_stamp"]:
        raise OffPin(f"klt resolved PDK {found.get('version')!r}; sim/pdk.json pins "
                     f"{pdk['sources_stamp']!r}")
    return ["--pdk", pdk["variant"], "--pdk-root", found["root"]]


def regenerate(klt: list[str], *, native: bool) -> int:
    """Run the checks and write their reports; nothing is written unless the gates pass."""
    try:
        pdk_args = resolve_pdk(klt)
    except OffPin as exc:
        print(f"run_drc.py: CANNOT VERIFY -- {exc}", file=sys.stderr)
        return 2
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    names = {target: f"layout/{target.partition}/drc-{target.stem}-{stamp}.report.json"
             for target in TARGETS}
    bare_name = f"layout/analog/drc-comparator-{stamp}.report.json"
    native_name = f"layout/analog/drc-comparator-native-{stamp}.report.json"
    taken = [name for name in (*names.values(), bare_name, native_name)
             if (REPO_ROOT / name).exists()]
    if taken:
        print(f"run_drc.py: a report of this second already exists: {taken[0]}; run again",
              file=sys.stderr)
        return 1

    bare = drc(klt, COMPARATOR, COMPARATOR_TOP, *pdk_args)
    assembly = drc(klt, ANALOG.layout, ANALOG.top, "--waivers", WAIVERS, *pdk_args)
    digital = drc(klt, DIGITAL.layout, DIGITAL.top, *pdk_args)
    diagnostic = drc(klt, COMPARATOR, COMPARATOR_TOP, "--engine", "klayout", *pdk_args) \
        if native else None
    for name, report in (("bare", bare), ("analog", assembly), ("digital", digital),
                         *((("native", diagnostic),) if diagnostic is not None else ())):
        if "status" not in report:
            print(f"FAIL: the {name} run wrote no verdict: {json.dumps(report)[:600]}",
                  file=sys.stderr)
            return 1

    pin = klt_pin()
    pdk_stamp = json.loads((REPO_ROOT / PDK_PIN).read_text(encoding="utf-8"))["sources_stamp"]
    problems = [f"analog: {problem}" for problem in report_problems(
        assembly, pin, pdk_stamp, waived=True)]
    problems += [f"digital: {problem}" for problem in report_problems(
        digital, pin, pdk_stamp, waived=False)]
    problems += [f"bare: {problem}" for problem in bare_problems(
        bare, assembly, sha256_file(REPO_ROOT / COMPARATOR))]
    problems += [f"analog: {problem}" for problem in waiver_problems(
        assembly, bare, json.loads((REPO_ROOT / WAIVERS).read_text(encoding="utf-8")),
        sha256_file(REPO_ROOT / WAIVERS),
        json.loads((REPO_ROOT / ROUTE_SUMMARY).read_text(encoding="utf-8"))["cells"][VENDORED_INSTANCE],
        assembly["dbu_um"])]
    decks = {provenance(report)["deck"]["content_hash"] for report in (assembly, bare, digital)}
    if len(decks) != 1:
        problems.append(f"the runs named {len(decks)} different decks: {sorted(decks)!r}")
    if diagnostic is not None:
        problems += [f"native: {problem}" for problem in native_problems(bare, diagnostic)]
    for problem in problems:
        print(f"FAIL: {problem}", file=sys.stderr)
    if problems:
        return 1

    written = {names[ANALOG]: assembly, bare_name: bare, names[DIGITAL]: digital}
    if diagnostic is not None:
        written[native_name] = diagnostic
    for name, report in written.items():
        with (REPO_ROOT / name).open("x", encoding="utf-8") as handle:
            handle.write(json.dumps(report, indent=2) + "\n")
        print(f"wrote {name}")
    print("\nCite them in manifests/sky130-sigma-delta-adc.json, then regenerate the verdict:")
    for target in TARGETS:
        print(f'  "{target.key}": ' + json.dumps({
            "file": names[target],
            "content_hash": provenance(written[names[target]])["input"]["content_hash"],
            "coverage_disclosed": disclosed(written[names[target]]),
        }, indent=2).replace("\n", "\n  "))
    return 0


def regenerate_top(klt: list[str]) -> int:
    """Run the assembled top alone and write one new report; the partitions' stand."""
    try:
        pdk_args = resolve_pdk(klt)
    except OffPin as exc:
        print(f"run_drc.py: CANNOT VERIFY -- {exc}", file=sys.stderr)
        return 2
    manifest = load(REPO_ROOT, MANIFEST)
    analog_rel = cited(ANALOG.key, manifest)
    analog, bare = load(REPO_ROOT, analog_rel), load(REPO_ROOT, bare_report(analog_rel))
    name = f"layout/top/drc-{TOP.stem}-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}.report.json"
    if (REPO_ROOT / name).exists():
        print(f"run_drc.py: {name} already exists; run again", file=sys.stderr)
        return 1
    top = drc(klt, TOP.layout, TOP.top, "--waivers", WAIVERS, *pdk_args)
    if "status" not in top:
        print(f"FAIL: the top run wrote no verdict: {json.dumps(top)[:600]}", file=sys.stderr)
        return 1
    pin = klt_pin()
    pdk_stamp = load(REPO_ROOT, PDK_PIN)["sources_stamp"]
    problems = [f"top: {problem}" for problem in report_problems(top, pin, pdk_stamp, waived=True)]
    problems += [f"bare: {problem}" for problem in bare_problems(
        bare, top, sha256_file(REPO_ROOT / COMPARATOR))]
    problems += [f"top: {problem}" for problem in waiver_problems(
        top, bare, load(REPO_ROOT, WAIVERS), sha256_file(REPO_ROOT / WAIVERS),
        placed_in_top(load(REPO_ROOT, ROUTE_SUMMARY)["cells"][VENDORED_INSTANCE],
                      load(REPO_ROOT, TOP_ASSEMBLY)), top["dbu_um"])]
    if provenance(top).get("deck", {}).get("content_hash") != \
            provenance(analog).get("deck", {}).get("content_hash"):
        problems.append("top: the deck differs from the analog report's")
    for problem in problems:
        print(f"FAIL: {problem}", file=sys.stderr)
    if problems:
        return 1
    with (REPO_ROOT / name).open("x", encoding="utf-8") as handle:
        handle.write(json.dumps(top, indent=2) + "\n")
    print(f"wrote {name}\n\nCite it in manifests/sky130-sigma-delta-adc.json:")
    print(f'  "{TOP.key}": ' + json.dumps({
        "file": name,
        "content_hash": provenance(top)["input"]["content_hash"],
        "coverage_disclosed": disclosed(top),
    }, indent=2).replace("\n", "\n  "))
    return 0


def check(klt: list[str], *, rerun: bool) -> int:
    """The gates on the committed JSON, then `klt drc --check` on each committed report."""
    problems = evidence_problems()
    for problem in problems:
        print(f"FAIL: {problem}", file=sys.stderr)
    if problems:
        return 1
    worst = 0
    for name in committed_reports():
        result = subprocess.run([*klt, "drc", "--check", name, *(["--rerun"] if rerun else [])],
                                cwd=REPO_ROOT)
        worst = max(worst, result.returncode)
    return worst


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--native", action="store_true",
                      help="with a regeneration, also run the PDK-native deck on the bare "
                           "comparator (needs a standalone klayout on PATH)")
    mode.add_argument("--check", action="store_true",
                      help="the gates on the committed evidence, then klt drc --check on "
                           "each committed report; write nothing")
    mode.add_argument("--rerun", action="store_true",
                      help="--check with a full deck re-run diffed against each report")
    mode.add_argument("--top", action="store_true",
                      help="run only the assembled top (waived as the analog partition is) and "
                           "write one new report; the committed partition reports stand")
    mode.add_argument("--verify", action="store_true",
                      help="the gates on the committed evidence alone: no klt, no PDK")
    mode.add_argument("--list-reports", action="store_true",
                      help="print the committed reports' paths, one per line")
    parser.add_argument("--klt", default=None,
                        help="klt executable to run (default: the pinned klt)")
    args = parser.parse_args(argv)
    if args.list_reports:
        print("\n".join(committed_reports()))
        return 0
    if args.verify:
        problems = evidence_problems()
        for problem in problems:
            print(f"FAIL: {problem}", file=sys.stderr)
        return 1 if problems else 0
    try:
        klt = pinned_klt(args.klt)
    except CannotVerify as exc:
        print(f"run_drc.py: CANNOT VERIFY -- {exc}", file=sys.stderr)
        return 2
    if args.check or args.rerun:
        return check(klt, rerun=args.rerun)
    if args.top:
        return regenerate_top(klt)
    return regenerate(klt, native=args.native)


if __name__ == "__main__":
    sys.exit(main())
