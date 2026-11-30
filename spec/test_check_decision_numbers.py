#!/usr/bin/env python3
"""Fixtures for the decision-record number invariant (issue #408).

Covers the behaviours the CI step relies on:

  * a clean tree passes -- distinct numbers, with and without corrigenda;
  * two primary records sharing a number fail, naming the number and both
    filenames -- the silent landing this issue fixes (three open PRs each
    carried a different `DR-007-*.md`, and git merged them without a
    conflict);
  * a corrigendum beside its parent is not a duplicate, and does not hide
    one either;
  * a three-way duplicate lists all three files;
  * a `DR-*.md` matching neither the primary nor the corrigendum shape is
    reported, not skipped;
  * a missing directory is an error, not a vacuous pass;
  * `main()` exits 1 with `::error` lines naming the number and every file,
    and exits 0 on the committed tree.

Run directly:  python3 -I -m unittest discover -s spec -p 'test_check_decision_numbers.py'
"""
from __future__ import annotations

import contextlib
import io
import tempfile
import unittest
from pathlib import Path

import check_decision_numbers as cdn

#: The committed decision records, as the CI step scans them.
COMMITTED_DIR = Path(__file__).resolve().parent / "decisions"


class FixtureTree(unittest.TestCase):
    """A temporary `spec/decisions/` directory holding only named files."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name).resolve()

    def write(self, *names: str) -> None:
        for name in names:
            (self.dir / name).write_text(f"# {name}\n", encoding="utf-8")

    def main(self) -> tuple[int, str]:
        """Run the CLI against the fixture tree; (exit code, stdout)."""
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = cdn.main(["--dir", str(self.dir)])
        return rc, out.getvalue()


class CleanTreeTests(FixtureTree):
    """Distinct numbers pass; corrigenda are exempt from the uniqueness set."""

    def test_distinct_numbers_pass(self) -> None:
        self.write("DR-001-evidence-split.md", "DR-002-pvt-corners.md")
        scan = cdn.scan(self.dir)
        self.assertEqual(scan.unclassified, [])
        self.assertEqual(cdn.duplicates(scan), [])
        rc, out = self.main()
        self.assertEqual(rc, 0)
        self.assertIn("every number unique", out)

    def test_corrigendum_beside_its_parent_passes(self) -> None:
        # The committed shape: DR-001 and DR-006 each carry one corrigendum,
        # DR-008 carries three, and none of that is a duplicate number.
        self.write(
            "DR-001-evidence-split.md",
            "DR-001-corrigendum-01.md",
            "DR-006-decimation-stopband-reading.md",
            "DR-006-corrigendum-01.md",
            "DR-008-digital-timing-corners.md",
            "DR-008-corrigendum-01.md",
            "DR-008-corrigendum-02.md",
            "DR-008-corrigendum-03.md",
        )
        scan = cdn.scan(self.dir)
        self.assertEqual(sorted(scan.primaries), [1, 6, 8])
        self.assertEqual(scan.corrigenda, 5)
        self.assertEqual(cdn.duplicates(scan), [])
        rc, out = self.main()
        self.assertEqual(rc, 0)
        self.assertIn("3 primary records and 5 corrigenda", out)

    def test_numbering_gaps_pass(self) -> None:
        # `main` has no DR-007 and no DR-009; a gap is not this check's
        # business.
        self.write("DR-006-decimation-stopband-reading.md", "DR-010-input-sampling-completeness.md")
        self.assertEqual(cdn.duplicates(cdn.scan(self.dir)), [])

    def test_empty_directory_passes(self) -> None:
        rc, out = self.main()
        self.assertEqual(rc, 0)
        self.assertIn("0 primary records", out)


class DuplicateTests(FixtureTree):
    """Two primary records sharing a number fail, naming number and files."""

    def test_duplicate_primary_fails_naming_number_and_both_files(self) -> None:
        # PR #115's and PR #199's records as they stood on 2026-11-30.
        self.write(
            "DR-007-single-bit-ideal-ceiling.md",
            "DR-007-comparator-trip-bracketing.md",
            "DR-002-pvt-corners.md",
        )
        duplicates = cdn.duplicates(cdn.scan(self.dir))
        self.assertEqual(len(duplicates), 1, duplicates)
        number, files = duplicates[0]
        self.assertEqual(number, 7)
        self.assertEqual(
            [f.name for f in files],
            [
                "DR-007-comparator-trip-bracketing.md",
                "DR-007-single-bit-ideal-ceiling.md",
            ],
        )

    def test_duplicate_exits_nonzero_with_annotations(self) -> None:
        self.write(
            "DR-007-single-bit-ideal-ceiling.md",
            "DR-007-comparator-trip-bracketing.md",
        )
        rc, out = self.main()
        self.assertEqual(rc, 1)
        self.assertEqual(out.count("::error"), 2, out)
        self.assertIn("DR-007", out)
        self.assertIn("DR-007-single-bit-ideal-ceiling.md", out)
        self.assertIn("DR-007-comparator-trip-bracketing.md", out)
        self.assertIn("2 decision records", out)
        self.assertNotIn("Traceback", out)

    def test_three_way_duplicate_lists_all_three(self) -> None:
        # PR #257's record too.
        self.write(
            "DR-007-single-bit-ideal-ceiling.md",
            "DR-007-comparator-trip-bracketing.md",
            "DR-007-integrator-coefficient-rescale.md",
        )
        rc, out = self.main()
        self.assertEqual(rc, 1)
        self.assertEqual(out.count("::error"), 3, out)
        for name in (
            "DR-007-single-bit-ideal-ceiling.md",
            "DR-007-comparator-trip-bracketing.md",
            "DR-007-integrator-coefficient-rescale.md",
        ):
            self.assertIn(name, out)
        self.assertIn("3 decision records", out)

    def test_corrigendum_does_not_mask_a_duplicate(self) -> None:
        self.write(
            "DR-007-single-bit-ideal-ceiling.md",
            "DR-007-comparator-trip-bracketing.md",
            "DR-007-corrigendum-01.md",
        )
        duplicates = cdn.duplicates(cdn.scan(self.dir))
        self.assertEqual(len(duplicates), 1, duplicates)
        self.assertEqual(len(duplicates[0][1]), 2)

    def test_two_numbers_can_both_be_duplicated(self) -> None:
        self.write(
            "DR-007-a.md",
            "DR-007-b.md",
            "DR-009-flicker-allocation.md",
            "DR-009-other.md",
        )
        rc, out = self.main()
        self.assertEqual(rc, 1)
        self.assertIn("DR-007", out)
        self.assertIn("DR-009", out)
        self.assertEqual(out.count("::error"), 4, out)


class UnclassifiedTests(FixtureTree):
    """A `DR-*.md` of neither shape is reported, never skipped."""

    def test_short_number_is_reported(self) -> None:
        self.write("DR-7-short-number.md")
        scan = cdn.scan(self.dir)
        self.assertEqual([f.name for f in scan.unclassified], ["DR-7-short-number.md"])
        self.assertEqual(scan.primaries, {})

    def test_missing_slug_is_reported(self) -> None:
        self.write("DR-007.md")
        self.assertEqual([f.name for f in cdn.scan(self.dir).unclassified], ["DR-007.md"])

    def test_short_corrigendum_sequence_is_reported(self) -> None:
        # Not read as a primary record with the slug "corrigendum-1": that
        # would make a misnamed corrigendum collide with its own parent.
        self.write("DR-008-corrigendum-1.md")
        self.assertEqual(
            [f.name for f in cdn.scan(self.dir).unclassified],
            ["DR-008-corrigendum-1.md"],
        )
        self.assertEqual(cdn.scan(self.dir).primaries, {})

    def test_corrigendum_without_a_sequence_is_reported(self) -> None:
        self.write("DR-012-corrigendum.md")
        self.assertEqual(
            [f.name for f in cdn.scan(self.dir).unclassified],
            ["DR-012-corrigendum.md"],
        )

    def test_corrigendum_with_a_trailing_slug_is_reported(self) -> None:
        self.write("DR-008-corrigendum-01-extra.md")
        self.assertEqual(
            [f.name for f in cdn.scan(self.dir).unclassified],
            ["DR-008-corrigendum-01-extra.md"],
        )

    def test_unclassified_exits_nonzero_naming_the_file(self) -> None:
        self.write("DR-001-evidence-split.md", "DR-7-short-number.md")
        rc, out = self.main()
        self.assertEqual(rc, 1)
        self.assertEqual(out.count("::error"), 1, out)
        self.assertIn("DR-7-short-number.md", out)
        self.assertIn("DR-NNN-", out)
        self.assertNotIn("Traceback", out)

    def test_unclassified_cannot_hide_behind_a_clean_duplicate_scan(self) -> None:
        # The exit status must reflect the unclassified file even though no
        # number is shared.
        self.write("DR-001-evidence-split.md", "DR-7-short-number.md")
        scan = cdn.scan(self.dir)
        self.assertEqual(cdn.duplicates(scan), [])
        self.assertEqual(len(scan.unclassified), 1)


class DirectoryTests(FixtureTree):
    """A directory that cannot be scanned is an error, not a pass."""

    def test_missing_directory_exits_nonzero(self) -> None:
        self.dir = self.dir / "nope"
        rc, out = self.main()
        self.assertEqual(rc, 1)
        self.assertEqual(out.count("::error"), 1, out)
        self.assertIn("not a directory", out)
        self.assertNotIn("Traceback", out)

    def test_non_dr_files_are_not_scanned(self) -> None:
        # The glob is `DR-*.md`: a lowercase twin, a non-Markdown file and a
        # README are not decision records and are left alone.
        self.write("DR-001-evidence-split.md")
        (self.dir / "dr-001-twin.md").write_text("twin\n", encoding="utf-8")
        (self.dir / "DR-002-notes.txt").write_text("notes\n", encoding="utf-8")
        (self.dir / "README.md").write_text("index\n", encoding="utf-8")
        scan = cdn.scan(self.dir)
        self.assertEqual(sorted(scan.primaries), [1])
        self.assertEqual(scan.unclassified, [])
        rc, _ = self.main()
        self.assertEqual(rc, 0)


class CommittedTreeTests(unittest.TestCase):
    """The committed `spec/decisions/` satisfies the invariant."""

    def test_committed_records_are_unique(self) -> None:
        scan = cdn.scan(COMMITTED_DIR)
        self.assertEqual(scan.unclassified, [], [f.name for f in scan.unclassified])
        self.assertEqual(cdn.duplicates(scan), [])
        self.assertGreaterEqual(len(scan.primaries), 1)
        self.assertGreaterEqual(scan.corrigenda, 1)

    def test_committed_tree_exits_zero(self) -> None:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = cdn.main([])
        self.assertEqual(rc, 0)
        self.assertIn("every number unique", out.getvalue())


if __name__ == "__main__":
    unittest.main()
