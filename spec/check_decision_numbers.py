#!/usr/bin/env python3
"""Check that every decision-record number is unique (issue #408).

`spec/decisions/` holds append-only decision records cited by number: the
`spec/README.md` index, other records, and issues (#264, #349). A record's
number lives only in its filename, so two PRs that each pick "the next free
DR number" from `main` add differently named files -- git merges them without
a conflict and the duplicate lands silently. Measured 2026-11-30 at `22a2597`:
no DR-007 on `main`, and three open PRs (#115, #199, #257) each carrying a
different `DR-007-*.md`. A duplicate cannot be cleaned up afterwards by
editing the older record, because ratified records are never edited.

The repo invariant this asserts:

  every primary record `DR-NNN-<slug>.md` has a number no other primary
  record uses;

  a corrigendum `DR-NNN-corrigendum-NN.md` shares its parent's number by
  design and is exempt -- and needs no check of its own, since its number
  and sequence fix the filename, so two cannot differ in name;

  a `DR-*.md` of neither shape is reported, not skipped: it is a record
  whose number this gate cannot see, and a gate that passes what it cannot
  parse is the silent landing this issue fixes.

How this arbitrates: CI checks out the pull-request merge ref, so a PR that
is re-run after the first claimant lands sees both files and goes red. It
cannot see sibling *open* PRs, so the first PR is never blocked and the
loser renumbers -- first merge keeps the number. Deliberately tool-free
(stdlib only) so it runs as a plain step in CI beside the files it guards,
in the style of `manifests/check_prose_counts.py`.

    python3 -I spec/check_decision_numbers.py             # the committed tree
    python3 -I spec/check_decision_numbers.py --dir D     # another tree

Exits 0 when every number is unique and every file is classified; exits 1
with one `::error file=...::` line per file claiming a shared number (each
naming the number and every file that claims it) and one per unclassified
file. A directory that is not there is an error, never a vacuous pass.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import NamedTuple

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DIR = REPO_ROOT / "spec" / "decisions"

# The corrigendum shape is tested first, and the primary shape refuses any
# slug that is or begins with "corrigendum": `DR-001-corrigendum-01.md` would
# otherwise also match as a primary record with the slug "corrigendum-01",
# and a malformed corrigendum (`-corrigendum-1.md`, `-corrigendum.md`) would
# be read as a primary that then collides with its own parent under a
# misleading "duplicate number" message. Three digits and a two-digit
# sequence are the committed convention (DR-001 ... DR-010, corrigendum
# 01 ... 03); anything else in the glob is unclassified rather than guessed
# at.
CORRIGENDUM = re.compile(r"^DR-(\d{3})-corrigendum-(\d{2})\.md$")
PRIMARY = re.compile(r"^DR-(\d{3})-(?!corrigendum(?:-|\.md$))(.+)\.md$")

#: What an unclassified file is told it should look like.
EXPECTED_SHAPES = "DR-NNN-<slug>.md or DR-NNN-corrigendum-NN.md"


class Scan(NamedTuple):
    """What one pass over a decisions directory found.

    `primaries` maps each number to the primary records claiming it, in
    filename order, so a number with two or more entries is the duplicate.
    `corrigenda` is a count: they are exempt from uniqueness and need no
    per-file record here. `unclassified` lists `DR-*.md` files of neither
    shape.
    """

    primaries: dict[int, list[Path]]
    corrigenda: int
    unclassified: list[Path]


def scan(dir_path: Path) -> Scan:
    """Classify every `DR-*.md` file directly under `dir_path`.

    Only the filename is read; a record's heading and body are not parsed,
    because the number is what citations and the index key on. Subdirectories
    and non-matching names are not decision records and are not scanned.
    """
    primaries: dict[int, list[Path]] = {}
    corrigenda = 0
    unclassified: list[Path] = []
    for path in sorted(dir_path.glob("DR-*.md"), key=lambda p: p.name):
        if not path.is_file():
            continue
        corrigendum = CORRIGENDUM.match(path.name)
        if corrigendum:
            corrigenda += 1
            continue
        primary = PRIMARY.match(path.name)
        if primary:
            primaries.setdefault(int(primary.group(1)), []).append(path)
        else:
            unclassified.append(path)
    return Scan(primaries, corrigenda, unclassified)


def duplicates(scan: Scan) -> list[tuple[int, list[Path]]]:
    """(number, files) for every number two or more primary records claim.

    Sorted by number; `files` is in filename order and lists every claimant,
    so a three-way duplicate names all three.
    """
    return [
        (number, files)
        for number, files in sorted(scan.primaries.items())
        if len(files) > 1
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--dir",
        type=Path,
        default=DEFAULT_DIR,
        help="directory of DR-*.md records to scan (default: %(default)s)",
    )
    args = parser.parse_args(argv)
    dir_path = args.dir.resolve()
    if not dir_path.is_dir():
        print(f"::error file={dir_path}::cannot scan decision records: not a directory")
        return 1

    found = scan(dir_path)
    failures = 0
    for path in found.unclassified:
        print(f"::error file={path}::not a decision-record filename: expected {EXPECTED_SHAPES}")
        failures += 1
    shared = duplicates(found)
    for number, files in shared:
        label = f"DR-{number:03d}"
        names = ", ".join(path.name for path in files)
        for path in files:
            print(
                f"::error file={path}::{label} is claimed by "
                f"{len(files)} decision records: {names}"
            )
        failures += 1

    if failures:
        labels = ", ".join(f"DR-{number:03d}" for number, _ in shared)
        print(
            f"decision-number check: FAIL - {len(shared)} number(s) claimed by "
            f"more than one record ({labels or 'none'}), "
            f"{len(found.unclassified)} unclassified file(s)"
        )
        return 1
    print(
        f"decision-number check: {len(found.primaries)} primary records and "
        f"{found.corrigenda} corrigenda; every number unique"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
