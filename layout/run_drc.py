#!/usr/bin/env python3
"""`klt drc` evidence for T1 item 3 in both partitions and the assembled top (issue #31).

    python3 layout/run_drc.py                 # regenerate: new, timestamped reports
    python3 layout/run_drc.py --top           # only the assembled top: one new report
    python3 layout/run_drc.py --check         # the gates on the committed evidence, then
                                              # klt drc --check on each committed report
    python3 layout/run_drc.py --rerun         # --check with a full deck re-run against each report
    python3 layout/run_drc.py --verify        # the gates on the committed JSON alone: no klt, no PDK
    python3 layout/run_drc.py --list-reports  # the committed reports, one per line (scripts/check-ci.sh)

Every report is `status: clean` with no waiver file: `layout/analog/modulator.gds`,
`layout/digital/decimator.gds` and `layout/top/adc_top.gds` under the sky130 curated deck.
The vendored comparator's waiver (DR-014) lapsed when the pin moved (#511): the comparator
stream at the new pin is clean under the same deck, so nothing is waived and a report that
applied a waiver file is refused.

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
from datetime import datetime, timezone
from pathlib import Path
from typing import NamedTuple

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))
import artifacts
MANIFEST = "manifests/sky130-sigma-delta-adc.json"
PIN_FILE = ".github/klt-version"
PDK_PIN = "sim/pdk.json"
DECK = "sky130"

COVERAGE_FIELDS = ("layers_in_stream_without_rules", "rules_skipped", "deck_scope")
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
#: The assembled top (issue #31): the same deck, no waiver. `klt signoff` has no row for
#: it, so the manifest cites it under `3.top` for this script and the reader only.
TOP = Target("top", "layout/top/adc_top.gds", "adc_top", "adc_top")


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


def committed_reports(root: Path = REPO_ROOT) -> tuple[str, ...]:
    """The item-3 reports the manifest's citations lead to, analog first."""
    manifest = load(root, MANIFEST)
    assembly = cited(ANALOG.key, manifest)
    reports = (assembly, cited(DIGITAL.key, manifest))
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


def report_problems(report: dict, pin: str, pdk_stamp: str) -> list[str]:
    """Why a `klt drc` envelope is not clean, complete evidence an item-3 claim can cite.

    A report that applied a waiver file is refused: nothing is waived (DR-014 lapsed, #511).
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
    if "waived_count" in report or (provenance(report).get("waivers") is not None):
        problems.append("a waiver file was applied")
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


def top_problems(root: Path, manifest: dict, pin: str, pdk_stamp: str, assembly: dict) -> list[str]:
    """Why the cited assembled-top report is not clean evidence."""
    rel = cited(TOP.key, manifest)
    if not (root / rel).is_file():
        return [f"cited evidence is missing: {rel}"]
    top = load(root, rel)
    problems = [f"{TOP.key} {rel}: {problem}"
                for problem in report_problems(top, pin, pdk_stamp)]
    entry = manifest["evidence"][TOP.key]
    entry = entry if isinstance(entry, dict) else {}
    if entry.get("content_hash") != provenance(top).get("input", {}).get("content_hash"):
        problems.append(f"{TOP.key}: the manifest pin is not the report's input content hash")
    if provenance(top).get("input", {}).get("content_hash") != sha256_file(root / TOP.layout):
        problems.append(f"{TOP.key}: the report did not check the committed {TOP.layout}")
    if entry.get("coverage_disclosed") != disclosed(top):
        problems.append(f"{TOP.key}: coverage_disclosed is not the report's own coverage block")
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
    missing = [rel for rel in (assembly_rel, digital_rel) if not (root / rel).is_file()]
    if missing:
        return [f"cited evidence is missing: {name}" for name in missing]
    assembly = load(root, assembly_rel)
    digital = load(root, digital_rel)

    problems = [f"{ANALOG.key} {assembly_rel}: {problem}"
                for problem in report_problems(assembly, pin, pdk["sources_stamp"])]
    problems += [f"digital {digital_rel}: {problem}"
                 for problem in report_problems(digital, pin, pdk["sources_stamp"])]
    for key, report in ((ANALOG.key, assembly), (DIGITAL.key, digital)):
        entry = manifest["evidence"].get(key)
        entry = entry if isinstance(entry, dict) else {}
        if entry.get("content_hash") != provenance(report).get("input", {}).get("content_hash"):
            problems.append(f"{key}: the manifest pin is not the report's input content hash")
        if entry.get("coverage_disclosed") != disclosed(report):
            problems.append(f"{key}: coverage_disclosed is not the report's own coverage block")
    for target, report in ((ANALOG, assembly), (DIGITAL, digital)):
        if provenance(report).get("input", {}).get("content_hash") != sha256_file(root / target.layout):
            problems.append(f"{target.key}: the report did not check the committed {target.layout}")
    decks = {provenance(report).get("deck", {}).get("content_hash") for report in (assembly, digital)}
    if len(decks) != 1:
        problems.append(f"the reports name {len(decks)} different decks: {sorted(decks)!r}")
    if manifest.get("require_coverage_disclosure") is not True:
        problems.append("the manifest does not switch on require_coverage_disclosure")
    if TOP.key in manifest["evidence"]:
        problems += top_problems(root, manifest, pin, pdk["sources_stamp"], assembly)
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
    with artifacts.inputs(REPO_ROOT, [layout]) as root:
        result = subprocess.run([*klt, "drc", layout, "--deck", DECK, "--top", top, *extra,
                                 "--format", "json"], cwd=root, text=True, capture_output=True)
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


def regenerate(klt: list[str]) -> int:
    """Run the checks and write their reports; nothing is written unless the gates pass."""
    try:
        pdk_args = resolve_pdk(klt)
    except OffPin as exc:
        print(f"run_drc.py: CANNOT VERIFY -- {exc}", file=sys.stderr)
        return 2
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    names = {target: f"layout/{target.partition}/drc-{target.stem}-{stamp}.report.json"
             for target in TARGETS}
    taken = [name for name in names.values() if (REPO_ROOT / name).exists()]
    if taken:
        print(f"run_drc.py: a report of this second already exists: {taken[0]}; run again",
              file=sys.stderr)
        return 1

    reports = {target: drc(klt, target.layout, target.top, *pdk_args) for target in TARGETS}
    for target, report in reports.items():
        if "status" not in report:
            print(f"FAIL: the {target.partition} run wrote no verdict: {json.dumps(report)[:600]}",
                  file=sys.stderr)
            return 1

    pin = klt_pin()
    pdk_stamp = json.loads((REPO_ROOT / PDK_PIN).read_text(encoding="utf-8"))["sources_stamp"]
    problems = [f"{target.partition}: {problem}" for target, report in reports.items()
                for problem in report_problems(report, pin, pdk_stamp)]
    decks = {provenance(report)["deck"]["content_hash"] for report in reports.values()}
    if len(decks) != 1:
        problems.append(f"the runs named {len(decks)} different decks: {sorted(decks)!r}")
    for problem in problems:
        print(f"FAIL: {problem}", file=sys.stderr)
    if problems:
        return 1

    for target, report in reports.items():
        with (REPO_ROOT / names[target]).open("x", encoding="utf-8") as handle:
            handle.write(json.dumps(report, indent=2) + "\n")
        print(f"wrote {names[target]}")
    print("\nCite them in manifests/sky130-sigma-delta-adc.json, then regenerate the verdict:")
    for target in TARGETS:
        print(f'  "{target.key}": ' + json.dumps({
            "file": names[target],
            "content_hash": provenance(reports[target])["input"]["content_hash"],
            "coverage_disclosed": disclosed(reports[target]),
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
    analog = load(REPO_ROOT, cited(ANALOG.key, manifest))
    name = f"layout/top/drc-{TOP.stem}-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}.report.json"
    if (REPO_ROOT / name).exists():
        print(f"run_drc.py: {name} already exists; run again", file=sys.stderr)
        return 1
    top = drc(klt, TOP.layout, TOP.top, *pdk_args)
    if "status" not in top:
        print(f"FAIL: the top run wrote no verdict: {json.dumps(top)[:600]}", file=sys.stderr)
        return 1
    pin = klt_pin()
    pdk_stamp = load(REPO_ROOT, PDK_PIN)["sources_stamp"]
    problems = [f"top: {problem}" for problem in report_problems(top, pin, pdk_stamp)]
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


def check(klt: list[str], *, rerun: bool, root: Path = REPO_ROOT) -> int:
    """The gates on the committed JSON, then `klt drc --check` on each committed report."""
    problems = evidence_problems(root)
    for problem in problems:
        print(f"FAIL: {problem}", file=sys.stderr)
    if problems:
        return 1
    worst = 0
    for name in committed_reports():
        result = subprocess.run([*klt, "drc", "--check", name, *(["--rerun"] if rerun else [])],
                                cwd=root)
        worst = max(worst, result.returncode)
    return worst


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true",
                      help="the gates on the committed evidence, then klt drc --check on "
                           "each committed report; write nothing")
    mode.add_argument("--rerun", action="store_true",
                      help="--check with a full deck re-run diffed against each report")
    mode.add_argument("--top", action="store_true",
                      help="run only the assembled top and "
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
        with artifacts.inputs(REPO_ROOT, [DIGITAL.layout, TOP.layout]) as root:
            problems = evidence_problems(root)
        for problem in problems:
            print(f"FAIL: {problem}", file=sys.stderr)
        return 1 if problems else 0
    try:
        klt = pinned_klt(args.klt)
    except CannotVerify as exc:
        print(f"run_drc.py: CANNOT VERIFY -- {exc}", file=sys.stderr)
        return 2
    if args.check or args.rerun:
        with artifacts.inputs(REPO_ROOT, [DIGITAL.layout, TOP.layout]) as root:
            return check(klt, rerun=args.rerun, root=root)
    if args.top:
        return regenerate_top(klt)
    return regenerate(klt)


if __name__ == "__main__":
    sys.exit(main())
