#!/usr/bin/env python3
"""Report-only provenance check for the committed B-model records (issue #410).

    python3 -I sim/bmodel/check_provenance.py
    python3 -I sim/bmodel/check_provenance.py --records-dir sim/bmodel/records --repo .

Re-hashes every code_sha256 entry of every records/*.json against the working
tree and prints one line per entry:

    OK        the file hashes to what the record stamped
    DRIFT     the file exists but its content changed since the record
    MISSING   the file is absent from the tree

and one line for a record that carries no map. A record is append-only
evidence, so its stamp is never rewritten: DRIFT is information about code
that moved on, never a failure. Exits 0 whatever the drift; non-zero only for
a record that cannot be read or parsed. CI runs only its unit tests (fixture
trees, plus one pass over the committed records in which a MISSING file is
reported, not asserted on), never the checker itself as a gate.
"""
import argparse
import collections
import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import run

OK, DRIFT, MISSING = "OK", "DRIFT", "MISSING"
Entry = collections.namedtuple("Entry", "rel stamped status tree")


def classify(repo, rel, stamped):
    """(status, sha256 of the file in the tree or None) for one map entry."""
    path = pathlib.Path(repo) / rel
    if not path.is_file():
        return MISSING, None
    got = run._sha256(path)
    return (OK if got == stamped else DRIFT), got


def check_record(path, repo):
    """(git_commit, [Entry], has_map) for one record, entries sorted by path.

    Raises OSError when the file cannot be read and ValueError when it is not
    a JSON object, its git_commit is not a string, or its code_sha256 is present
    but not a map of repo-relative path (resolving under the repo) -> string: the
    only conditions the checker exits non-zero on. An omitted or null-free map
    is valid; a present one must be an object. Opens the record for reading
    only.
    """
    with open(path) as f:
        rec = json.load(f)
    if not isinstance(rec, dict):
        raise ValueError(f"{path}: not a JSON object")
    commit = rec.get("git_commit")
    if commit is not None and not isinstance(commit, str):
        raise ValueError(f"{path}: git_commit is not a string")
    has_map = "code_sha256" in rec
    cmap = rec["code_sha256"] if has_map else {}
    if not isinstance(cmap, dict):
        raise ValueError(f"{path}: code_sha256 is not an object")
    root = pathlib.Path(repo).resolve()
    for rel, sha in cmap.items():
        if not isinstance(sha, str):
            raise ValueError(f"{path}: code_sha256[{rel!r}] is not a string")
        if pathlib.PurePath(rel).is_absolute() or not (root / rel).resolve().is_relative_to(root):
            raise ValueError(f"{path}: code_sha256 key {rel!r} is not a path under the repo")
    entries = [Entry(rel, sha, *classify(repo, rel, sha)) for rel, sha in sorted(cmap.items())]
    return commit, entries, not has_map


def show(path):
    try:
        return str(path.relative_to(pathlib.Path.cwd()))
    except ValueError:
        return str(path)


def main(argv=None):
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--records-dir", default=str(run.RECORDS),
                    help="directory of *.json records (default: sim/bmodel/records)")
    ap.add_argument("--repo", default=str(run.REPO),
                    help="tree the record paths are resolved against (default: the repo)")
    a = ap.parse_args(argv)
    records_dir = pathlib.Path(a.records_dir)
    if not records_dir.is_dir():
        ap.error(f"{a.records_dir}: not a directory")
    paths = sorted(records_dir.glob("*.json"))
    tally = {OK: 0, DRIFT: 0, MISSING: 0}
    mapped = unmapped = bad = 0
    for path in paths:
        try:
            commit, entries, has_map = check_record(path, a.repo)
        except (OSError, ValueError) as e:
            print(f"MALFORMED  {show(path)}: {e}", file=sys.stderr)
            bad += 1
            continue
        head = f"{show(path)}  git {commit[:10] if commit else '-'}"
        print(head + ("  no code_sha256 map" if has_map else ""))
        for e in entries:
            line = f"  {e.status:<8}  {e.rel}"
            if e.status == DRIFT:
                line += f"   stamped {e.stamped[:12]}  tree {e.tree[:12]}"
            elif e.status == MISSING:
                line += f"   stamped {e.stamped[:12]}"
            print(line)
            tally[e.status] += 1
        mapped, unmapped = mapped + (not has_map), unmapped + has_map
    malformed = f", {bad} malformed" if bad else ""
    print(f"{len(paths)} records: {mapped} with a code_sha256 map, {unmapped} without{malformed}; "
          f"{sum(tally.values())} entries: {tally[OK]} OK, {tally[DRIFT]} DRIFT, {tally[MISSING]} MISSING")
    print("DRIFT is information, not a failure: records are append-only, so a stamp is never "
          "rewritten (sim/bmodel/README.md)")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
