"""Tests for the B-model provenance checker (issue #410). Run:
python3 -I -m unittest discover -s sim/bmodel -p 'test_*.py'

Fixture records in a temporary tree -- matching, drifted, missing-file,
no-map, extra-path and malformed -- each asserting the classification and the
exit status, plus one pass over the committed records with default arguments.
"""
import contextlib
import hashlib
import io
import json
import pathlib
import tempfile
import unittest

import check_provenance as cp

HERE = pathlib.Path(__file__).resolve().parent
COMMITTED = HERE / "records"
SOURCES = ("sim/bmodel/model.py", "sim/bmodel/sndr.py", "sim/bmodel/run.py")


def digest(path):
    return hashlib.sha256(pathlib.Path(path).read_bytes()).hexdigest()


def record_names(out):
    """The record header lines of a report, by file name."""
    return [pathlib.Path(l.split("  git ")[0]).name for l in out.splitlines() if "  git " in l]


class Tree:
    """A temporary repo: three source files under sim/bmodel/ and a records/ dir."""

    def __init__(self, root):
        self.root = pathlib.Path(root)
        self.src = {}
        for rel in SOURCES:
            path = self.root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(f"# {rel}\n")
            self.src[rel] = path
        self.records = self.root / "records"
        self.records.mkdir()

    def add(self, rel, text):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        self.src[rel] = path
        return path

    def stamp(self, *rels):
        return {rel: digest(self.src[rel]) for rel in rels}

    def record(self, name, code_sha256=..., raw=None, **fields):
        rec = {"source": "B (fixture)", "git_commit": "1" * 40, **fields}
        if code_sha256 is not ...:
            rec["code_sha256"] = code_sha256
        path = self.records / name
        path.write_text(raw if raw is not None else json.dumps(rec, indent=2) + "\n")
        return path


class CheckerCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tree = Tree(tmp.name)

    def run_checker(self, argv=()):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = cp.main(["--records-dir", str(self.tree.records),
                          "--repo", str(self.tree.root), *argv])
        return rc, out.getvalue(), err.getvalue()


class Classification(CheckerCase):
    def test_matching_record_is_all_ok(self):
        self.tree.record("a.json", self.tree.stamp(*SOURCES))
        rc, out, err = self.run_checker()
        self.assertEqual((rc, err), (0, ""))
        self.assertEqual([l.split()[:2] for l in out.splitlines() if l.startswith("  ")],
                         [["OK", rel] for rel in sorted(SOURCES)])
        self.assertIn("3 entries: 3 OK, 0 DRIFT, 0 MISSING", out)

    def test_drifted_file_is_reported_with_both_hashes_and_exit_zero(self):
        self.tree.record("a.json", self.tree.stamp(*SOURCES))
        old = digest(self.tree.src["sim/bmodel/run.py"])
        self.tree.src["sim/bmodel/run.py"].write_text("# edited after the record\n")
        rc, out, _ = self.run_checker()
        self.assertEqual(rc, 0)
        line = next(l for l in out.splitlines() if "run.py" in l)
        self.assertTrue(line.lstrip().startswith("DRIFT"), line)
        self.assertIn(old[:12], line)
        self.assertIn(digest(self.tree.src["sim/bmodel/run.py"])[:12], line)
        self.assertEqual(sum(l.lstrip().startswith("OK") for l in out.splitlines()), 2)
        self.assertIn("3 entries: 2 OK, 1 DRIFT, 0 MISSING", out)

    def test_file_absent_from_the_tree_is_missing(self):
        self.tree.record("a.json", {"sim/bmodel/gone.py": "0" * 64})
        rc, out, _ = self.run_checker()
        self.assertEqual(rc, 0)
        self.assertIn("MISSING   sim/bmodel/gone.py", out)
        self.assertIn("1 entries: 0 OK, 0 DRIFT, 1 MISSING", out)

    def test_record_without_map_is_listed_and_has_no_entries(self):
        self.tree.record("old.json")
        rc, out, _ = self.run_checker()
        self.assertEqual(rc, 0)
        self.assertEqual(out.splitlines()[:2],
                         [f"{self.tree.records / 'old.json'}  git 1111111111  no code_sha256 map",
                          "1 records: 0 with a code_sha256 map, 1 without; 0 entries: 0 OK, 0 DRIFT, 0 MISSING"])

    def test_extra_path_in_the_map_is_classified_like_the_rest(self):
        self.tree.add("sim/bmodel/span_seed_spread.py", "# extra\n")
        extra = "sim/bmodel/span_seed_spread.py"
        self.tree.record("a.json", self.tree.stamp(*SOURCES, extra))
        self.tree.src[extra].write_text("# drifted extra\n")
        rc, out, _ = self.run_checker()
        self.assertEqual(rc, 0)
        self.assertIn(f"DRIFT     {extra}", out)
        self.assertIn("4 entries: 3 OK, 1 DRIFT, 0 MISSING", out)

    def test_record_without_git_commit_shows_a_dash(self):
        self.tree.record("a.json", git_commit=None)
        rc, out, _ = self.run_checker()
        self.assertEqual(rc, 0)
        self.assertIn(f"{self.tree.records / 'a.json'}  git -  no code_sha256 map", out)

    def test_records_are_listed_in_name_order(self):
        for name in ("c.json", "a.json", "b.json"):
            self.tree.record(name)
        _, out, _ = self.run_checker()
        self.assertEqual(record_names(out), ["a.json", "b.json", "c.json"])
        self.assertIn("3 records: 0 with a code_sha256 map, 3 without;", out)


class NeverRewrites(CheckerCase):
    def test_no_record_byte_changes_on_any_status(self):
        self.tree.record("ok.json", self.tree.stamp(*SOURCES))
        self.tree.record("drift.json", self.tree.stamp(*SOURCES))
        self.tree.record("missing.json", {"sim/bmodel/gone.py": "0" * 64})
        self.tree.record("nomap.json")
        self.tree.record("bad.json", raw="{")
        self.tree.src["sim/bmodel/run.py"].write_text("# edited\n")
        before = {p: p.read_bytes() for p in self.tree.records.iterdir()}
        self.run_checker()
        after = {p: p.read_bytes() for p in self.tree.records.iterdir()}
        self.assertEqual(before, after)
        self.assertEqual(sorted(p.name for p in after),
                         ["bad.json", "drift.json", "missing.json", "nomap.json", "ok.json"])


class Malformed(CheckerCase):
    def assert_rejected(self, **kw):
        path = self.tree.record("bad.json", **kw)
        rc, out, err = self.run_checker()
        self.assertEqual(rc, 1)
        self.assertEqual(record_names(out), [])
        self.assertFalse(any(l.startswith("  ") for l in out.splitlines()), out)
        self.assertEqual(err.count("\n"), 1, err)
        self.assertIn("MALFORMED", err)
        self.assertIn(str(path), err)
        self.assertIn("1 records: 0 with a code_sha256 map, 0 without, 1 malformed;", out)

    def test_unparseable_json(self):
        self.assert_rejected(raw="{")

    def test_non_utf8_bytes(self):
        path = self.tree.records / "bad.json"
        path.write_bytes(b"\xff\xfe")
        rc, _, err = self.run_checker()
        self.assertEqual(rc, 1)
        self.assertIn(str(path), err)

    def test_record_that_is_not_an_object(self):
        self.assert_rejected(raw="[]")

    def test_map_that_is_not_an_object(self):
        self.assert_rejected(code_sha256="sim/bmodel/run.py")

    def test_stamp_that_is_not_a_string(self):
        self.assert_rejected(code_sha256={"sim/bmodel/run.py": 123})

    def assert_later_record_survives(self, **kw):
        self.tree.record("a_bad.json", **kw)
        self.tree.record("b_good.json", self.tree.stamp(*SOURCES))
        rc, out, err = self.run_checker()
        self.assertEqual(rc, 1)
        self.assertEqual(record_names(out), ["b_good.json"])
        self.assertIn("MALFORMED", err)
        self.assertIn("1 malformed", out)
        self.assertIn("3 entries: 3 OK", out)

    def test_git_commit_that_is_not_a_string(self):
        self.assert_later_record_survives(git_commit=123)

    def test_null_code_sha256_is_not_a_legacy_record(self):
        self.assert_later_record_survives(code_sha256=None)

    def test_absolute_key_is_rejected(self):
        self.assert_later_record_survives(
            code_sha256={str(self.tree.src["sim/bmodel/run.py"]): "0" * 64})

    def test_key_escaping_the_repo_is_rejected(self):
        self.assert_later_record_survives(code_sha256={"../outside.py": "0" * 64})

    def test_symlink_escaping_the_repo_is_rejected(self):
        with tempfile.TemporaryDirectory() as other:
            (pathlib.Path(other) / "x.py").write_text("x\n")
            (self.tree.root / "link.py").symlink_to(pathlib.Path(other) / "x.py")
            self.assert_later_record_survives(code_sha256={"link.py": "0" * 64})

    def test_one_bad_record_does_not_hide_the_rest(self):
        self.tree.record("good.json", self.tree.stamp(*SOURCES))
        self.tree.record("bad.json", raw="{")
        rc, out, err = self.run_checker()
        self.assertEqual(rc, 1)
        self.assertEqual(out.splitlines()[0], f"{self.tree.records / 'good.json'}  git 1111111111")
        self.assertEqual(sum(l.lstrip().startswith("OK") for l in out.splitlines()), 3)
        self.assertIn(str(self.tree.records / "bad.json"), err)

    def test_missing_records_dir_is_a_usage_error(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as cm:
            cp.main(["--records-dir", str(self.tree.root / "nope"), "--repo", str(self.tree.root)])
        self.assertEqual(cm.exception.code, 2)


class CommittedRecords(unittest.TestCase):
    """The checker's defaults are the committed tree, and it walks all of it."""

    def test_default_arguments_walk_every_committed_record(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            rc = cp.main([])
        self.assertEqual(rc, 0)
        lines = out.getvalue().splitlines()
        self.assertEqual(record_names(out.getvalue()),
                         sorted(p.name for p in COMMITTED.glob("*.json")))
        statuses = {l.split()[0] for l in lines if l.startswith("  ")}
        self.assertLessEqual(statuses, {"OK", "DRIFT", "MISSING"})

    def test_committed_paths_are_resolved_under_the_repo(self):
        for path in sorted(COMMITTED.glob("*.json")):
            _, entries, _ = cp.check_record(path, cp.run.REPO)
            for e in entries:
                target = cp.run.REPO / e.rel
                if e.status == cp.MISSING:  # a retired file stays report-only
                    self.assertFalse(target.is_file(), (path.name, e.rel))
                else:
                    self.assertEqual(e.tree, digest(target), (path.name, e.rel))


if __name__ == "__main__":
    unittest.main()
