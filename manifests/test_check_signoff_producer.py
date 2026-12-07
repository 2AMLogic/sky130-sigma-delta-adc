#!/usr/bin/env python3
"""Fixtures for the verdict-of-record producer pin (issue #483).

Covers the behaviours the CI step relies on:

  * a record whose `build.version` equals `.github/klt-version` passes;
  * a record rendered by any other klt fails, naming both versions -- the
    behaviour the workflow's byte-compare used to give the record for free,
    and which `klt signoff --check` excludes on purpose (the whole `build`
    block describes how an install was provisioned, not only which release
    it is);
  * the pin is read whitespace-stripped, so the committed
    `.github/klt-version` (one line, trailing newline) and a bare `X.Y.Z`
    compare equal;
  * a missing or empty pin file, an unreadable or unparseable record, a
    record with no `build` block and one whose `build.version` is missing
    or not a string are each one `::error` annotation and exit 1, never a
    traceback.

Plus the committed tree itself satisfies the invariant, and the issue's
negative control -- a copy of the committed record with another
`build.version` -- fails the checker.

Run directly:  python3 -I -m unittest discover -s manifests -p 'test_check_signoff_producer.py'
"""
from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

import check_signoff_producer as csp

REPO_ROOT = Path(__file__).resolve().parent.parent
COMMITTED_RECORD = REPO_ROOT / "manifests" / "sky130-sigma-delta-adc.signoff.json"
COMMITTED_PIN = REPO_ROOT / ".github" / "klt-version"


class FixtureTree(unittest.TestCase):
    """A temporary repo root holding one record and one pin file."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def write_record(self, version: object = "0.10.0", **build: object) -> Path:
        """Write a record whose `build` block names `version` by default."""
        block: dict[str, object] = {"version": version}
        block.update(build)
        return self.write_record_raw({"block": "fixture-block", "build": block})

    def write_record_raw(self, payload: object) -> Path:
        """Write a record verbatim, for malformed-record cases."""
        path = self.root / "manifests" / "record.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(payload, str):
            path.write_text(payload, encoding="utf-8")
        else:
            path.write_text(json.dumps(payload), encoding="utf-8")
        return path

    def write_pin(self, text: str = "0.10.0\n") -> Path:
        path = self.root / ".github" / "klt-version"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def run_main(self, record: Path | None = None, pin: Path | None = None) -> tuple[int, str]:
        record = record or self.root / "manifests" / "record.json"
        pin = pin or self.root / ".github" / "klt-version"
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = csp.main(["--record", str(record), "--pin-file", str(pin)])
        return rc, out.getvalue()


class MatchingTests(FixtureTree):
    """A record rendered under the pin passes; any other producer fails."""

    def test_record_under_the_pin_exits_zero(self) -> None:
        record = self.write_record()
        pin = self.write_pin()
        rc, out = self.run_main(record, pin)
        self.assertEqual(rc, 0, out)
        self.assertIn("0.10.0", out)
        self.assertNotIn("::error", out)

    def test_other_release_fails_naming_both_versions(self) -> None:
        record = self.write_record(version="0.9.2")
        pin = self.write_pin()
        rc, out = self.run_main(record, pin)
        self.assertEqual(rc, 1)
        self.assertEqual(out.count("::error"), 1, out)
        self.assertIn(f"::error file={record}::", out)
        self.assertIn("0.9.2", out)
        self.assertIn("0.10.0", out)

    def test_dev_build_fails_like_another_release(self) -> None:
        # A host dev build can satisfy a stale `uvx --from` cache; it can
        # never equal a `==X.Y.Z` pin, and neither can its record.
        record = self.write_record(version="0.10.1.dev863+gdee17b40546f")
        rc, out = self.run_main(record, self.write_pin())
        self.assertEqual(rc, 1)
        self.assertIn("0.10.1.dev863+gdee17b40546f", out)

    def test_newer_release_fails(self) -> None:
        record = self.write_record(version="0.11.0")
        rc, out = self.run_main(record, self.write_pin())
        self.assertEqual(rc, 1)
        self.assertIn("0.11.0", out)

    def test_pin_is_compared_whitespace_stripped(self) -> None:
        record = self.write_record()
        for pin_text in ("0.10.0", "0.10.0\n", " 0.10.0 \n\n"):
            with self.subTest(pin=pin_text):
                rc, out = self.run_main(record, self.write_pin(pin_text))
                self.assertEqual(rc, 0, out)


class MalformedInputTests(FixtureTree):
    """A check error is one annotation and exit 1, never a traceback."""

    def assert_check_error(self, rc: int, out: str, path: Path) -> None:
        self.assertEqual(rc, 1, out)
        self.assertEqual(out.count("::error"), 1, out)
        self.assertIn(f"::error file={path}::", out)
        self.assertNotIn("Traceback", out)

    def test_missing_pin_file(self) -> None:
        record = self.write_record()
        rc, out = self.run_main(record, self.root / ".github" / "klt-version")
        self.assert_check_error(rc, out, self.root / ".github" / "klt-version")

    def test_empty_pin_file(self) -> None:
        record = self.write_record()
        pin = self.write_pin("\n")
        rc, out = self.run_main(record, pin)
        self.assert_check_error(rc, out, pin)

    def test_unparseable_record(self) -> None:
        record = self.write_record_raw("{not json")
        pin = self.write_pin()
        rc, out = self.run_main(record, pin)
        self.assert_check_error(rc, out, record)

    def test_non_object_record(self) -> None:
        record = self.write_record_raw([1, 2, 3])
        rc, out = self.run_main(record, self.write_pin())
        self.assert_check_error(rc, out, record)

    def test_record_without_build_block(self) -> None:
        # A report predating the `build` block verifies under
        # `klt signoff --check`; it cannot name its producer, so it fails here.
        record = self.write_record_raw({"block": "fixture-block"})
        rc, out = self.run_main(record, self.write_pin())
        self.assert_check_error(rc, out, record)

    def test_build_is_not_an_object(self) -> None:
        record = self.write_record_raw({"block": "fixture-block", "build": "0.10.0"})
        rc, out = self.run_main(record, self.write_pin())
        self.assert_check_error(rc, out, record)

    def test_build_without_version(self) -> None:
        record = self.write_record_raw(
            {"block": "fixture-block", "build": {"git_commit": "9152898a"}}
        )
        rc, out = self.run_main(record, self.write_pin())
        self.assert_check_error(rc, out, record)

    def test_build_version_not_a_string(self) -> None:
        for version in (None, 10, True):
            with self.subTest(version=version):
                record = self.write_record(version=version)
                rc, out = self.run_main(record, self.write_pin())
                self.assert_check_error(rc, out, record)

    def test_build_version_empty(self) -> None:
        record = self.write_record(version="")
        rc, out = self.run_main(record, self.write_pin())
        self.assert_check_error(rc, out, record)


class CommittedTreeTests(unittest.TestCase):
    """The committed record names the committed pin as its producer."""

    def test_committed_record_is_rendered_under_the_committed_pin(self) -> None:
        record = COMMITTED_RECORD
        pin = COMMITTED_PIN
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = csp.main(["--record", str(record), "--pin-file", str(pin)])
        self.assertEqual(rc, 0, out.getvalue())

    def test_other_build_version_in_the_committed_record_fails(self) -> None:
        # The issue's negative control: a `build.version` other than the pin
        # in the committed record makes the producer-pin entry fail.
        record = json.loads(COMMITTED_RECORD.read_text(encoding="utf-8"))
        self.assertEqual(record["build"]["version"], csp.read_pin(COMMITTED_PIN))
        record["build"]["version"] = "0.0.0"
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        edited = Path(tmp.name) / "record.json"
        edited.write_text(json.dumps(record), encoding="utf-8")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = csp.main(["--record", str(edited), "--pin-file", str(COMMITTED_PIN)])
        self.assertEqual(rc, 1)
        self.assertIn("0.0.0", out.getvalue())
        self.assertIn("::error", out.getvalue())
