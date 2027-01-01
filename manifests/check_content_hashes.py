#!/usr/bin/env python3
"""Check the manifest's `content_hash` pins are verifiable (issue #155).

`manifests/sky130-sigma-delta-adc.json` pins a `content_hash` on each evidence
citation, and the pinned `klt signoff` verifies a citation's pin only against
the cited file's own `provenance.input.content_hash` -- never against the
cited file's raw bytes. Two consequences, measured against klt 0.8.0
(`.github/klt-version`) while diagnosing issue #155, make the pins worth a
repo-side gate:

  * A pin on a file with no `provenance` block (the generic item-8 envelope)
    can never grade `met`: klt refuses it as `unverifiable_provenance`
    whatever the value, and while the envelope also fails its own check
    (`check_failed`) that refusal is masked -- which is how item 8's stale pin
    sat unnoticed. The pin is a latent blocker; the fix is to omit the field,
    not to refresh it.
  * No other CI step compares the pins at all, so a value that drifts from
    the declared input it names, or a `not_applicable` binding that stops
    matching the file it binds, stays invisible until grading reaches it --
    which for a failing item may be never.

The repo invariant this asserts (issue #155, "Verified corrections"):

  a citation declares a `content_hash` if and only if the cited file carries
  `provenance.input.content_hash`, and then the pin equals it -- enforced
  in both directions (issue #215: a citation omitting the pin on a file
  that carries one fails too);

  a `not_applicable` `spec`/`statement` binding instead pins the cited
  file's own sha256.

Declared pins are not unique: two entries may cite different files that
attest the same declared input (2.digital and 3.digital share one value), so
pins are compared per entry, never for uniqueness across the manifest.

Read the supplied manifest in place, even for an untracked candidate.
If its checkout selects a stored revision of cited evidence, the pinned
`klt` must verify and retrieve that revision before the pin can be checked.

    python3 -I manifests/check_content_hashes.py                # the committed manifest
    python3 -I manifests/check_content_hashes.py --manifest P   # another manifest

Exits 0 when every declared pin verifies; exits 1 with one
`::error file=...::` line per violation, naming the offending evidence key
and both hashes.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from contextlib import ExitStack
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))
import artifacts

DEFAULT_MANIFEST = REPO_ROOT / "manifests" / "sky130-sigma-delta-adc.json"


def sha256_file(path: Path) -> str:
    """`sha256:`-prefixed digest of `path`, matching the manifest's form."""
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


def provenance_input_hash(path: Path) -> str | None:
    """The file's `provenance.input.content_hash`, or None when absent."""
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        return None
    provenance = data.get("provenance")
    if not isinstance(provenance, dict):
        return None
    source = provenance.get("input")
    if not isinstance(source, dict):
        return None
    content_hash = source.get("content_hash")
    return content_hash if isinstance(content_hash, str) else None


def check_binding(key: str, binding: object, root: Path, pins_own_file: bool) -> list[str]:
    """Violations for one evidence binding.

    `pins_own_file=False` is a citation: the citation must declare a pin if
    and only if the cited file carries `provenance.input.content_hash`, and
    then the pin must equal it -- a missing pin where the file carries one
    is a violation naming the hash the pin should carry (issue #215), and
    absence stays valid only when the file carries none (5.digital[1]
    today). `pins_own_file=True` is a `not_applicable` `spec`/`statement`
    binding: the pin is required, and must equal the cited file's own
    sha256, which is what klt hash-binds.
    """
    if not isinstance(binding, dict):
        return [f"{key}: evidence entry is not a JSON object"]
    rel = binding.get("file")
    if not isinstance(rel, str) or not rel.strip():
        return [f'{key}: entry names no "file"']
    if Path(rel).is_absolute() or ".." in Path(rel).parts:
        return [f"{key}: expected a repository-relative citation: {rel}"]
    path = root / rel
    if not path.is_file():
        return [f"{key}: cited file {rel} does not exist"]
    declared = binding.get("content_hash")

    if pins_own_file:
        if not isinstance(declared, str) or not declared:
            return [
                f"{key}: not_applicable binding cites {rel} with no "
                "content_hash pin; a not_applicable spec/statement binding "
                "pins the cited file's own sha256"
            ]
        actual = sha256_file(path)
        if declared != actual:
            return [
                f"{key}: declares content_hash {declared}, but {rel}'s own "
                f"sha256 is {actual}"
            ]
        return []

    missing_pin = declared is None
    if not missing_pin and (not isinstance(declared, str) or not declared):
        return [f"{key}: content_hash must be a `sha256:...` string"]
    try:
        declared_input = provenance_input_hash(path)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        if missing_pin:
            return []
        return [f"{key}: cited file {rel} is not readable JSON: {exc}"]
    if missing_pin:
        if declared_input is not None:
            return [
                f"{key}: cites {rel}, which carries provenance.input."
                f"content_hash ({declared_input}), but declares no "
                "content_hash pin; the invariant is if-and-only-if -- add "
                "the pin (issue #215)"
            ]
        return []
    if declared_input is None:
        return [
            f"{key}: declares content_hash {declared}, but {rel} carries no "
            "provenance.input.content_hash; klt grades such a pin "
            "`unverifiable_provenance`, so the citation can never grade met "
            "-- omit the field or add the provenance block (issue #155)"
        ]
    if declared != declared_input:
        return [
            f"{key}: declares content_hash {declared}, but {rel}'s "
            f"provenance.input.content_hash is {declared_input}"
        ]
    return []


def has_artifact_index(root: Path) -> bool:
    """Allow standalone evidence trees and checkouts predating artifact storage."""
    index = root / artifacts.INDEX
    if index.exists() or index.is_symlink():
        return True
    if not (root / ".git").exists():
        return False
    # A deleted selection must fail verification, never revive the old bytes.
    with artifacts.isolated_git():
        return bool(subprocess.check_output(["git", "ls-tree", "HEAD", "--", artifacts.INDEX], cwd=root))


def check_manifest(manifest_path: Path) -> list[str]:
    """All violations in the manifest at `manifest_path`.

    Cited paths are repo-root-relative and the manifest lives under
    `<root>/manifests/`, so the root the citations resolve against is the
    manifest's grandparent directory.
    """
    root = manifest_path.resolve().parent.parent
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(manifest, dict):
        return ["manifest top level is not a JSON object"]
    evidence = manifest.get("evidence")
    if not isinstance(evidence, dict):
        return ['manifest has no "evidence" object to check']
    return check_evidence(evidence, root)


def check_evidence(evidence: dict, root: Path) -> list[str]:
    """Check the supplied bindings against the revisions selected in `root`."""
    violations: list[str] = []
    bindings: list[tuple[str, object, bool]] = []
    for key, value in evidence.items():
        if isinstance(value, list):
            for index, element in enumerate(value):
                bindings.append((f"{key}[{index}]", element, False))
        elif isinstance(value, dict) and isinstance(value.get("not_applicable"), dict):
            for role, binding in value["not_applicable"].items():
                bindings.append((f"{key}.{role}", binding, True))
        elif isinstance(value, dict):
            bindings.append((key, value, False))
        else:
            violations.append(
                f"{key}: evidence entry is neither a citation, a list of "
                "citations, nor a not_applicable binding"
            )
    # Resolve all cited outputs together. Only evidence reads switch trees.
    cited = {
        Path(binding["file"]).as_posix()
        for _, binding, _ in bindings
        if isinstance(binding, dict) and isinstance(binding.get("file"), str)
    }
    with ExitStack() as stack:
        evidence_root = root
        try:
            if cited & artifacts.OUTPUTS and has_artifact_index(root):
                evidence_root = stack.enter_context(artifacts.inputs(root, cited))
        except (OSError, ValueError, KeyError, TypeError, AttributeError, subprocess.CalledProcessError) as exc:
            return [f"cannot resolve cited evidence: {exc}"]
        for key, binding, pins_own_file in bindings:
            violations.extend(check_binding(key, binding, evidence_root, pins_own_file))
    return violations


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--manifest",
        type=Path,
        default=DEFAULT_MANIFEST,
        help="manifest to check (default: %(default)s)",
    )
    args = parser.parse_args(argv)
    try:
        violations = check_manifest(args.manifest)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        print(f"::error file={args.manifest}::cannot check manifest: {exc}")
        return 1
    for violation in violations:
        print(f"::error file={args.manifest}::{violation}")
    if violations:
        print(f"content-hash check: {len(violations)} violation(s) in {args.manifest}")
        return 1
    print(f"content-hash check: every declared pin in {args.manifest} verifies")
    return 0


if __name__ == "__main__":
    sys.exit(main())
