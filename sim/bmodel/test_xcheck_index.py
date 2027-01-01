"""Regression tests for the T sample index on the cross-check CLI."""
import contextlib
import io
import json
import pathlib
import tempfile
import unittest
from unittest import mock

import run
import xcheck

HERE = pathlib.Path(__file__).resolve().parent
REPO = run.REPO


class IndexedTransientSamples(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.tmp = pathlib.Path(scratch.name).resolve()
        tran = REPO / "sim/modulator-tran"
        self.record = json.loads((tran / "record-long-ib10u-tt.json").read_text())
        self.source = self.tmp / "sim/modulator-tran/record-long-ib10u-tt-rerun.json"
        cid, entry = next(iter(self.record["samples"].items()))
        data = (tran / entry["file"]).read_bytes()
        entry["file"] = "samples-record-long-ib10u-tt-rerun/tt-1.800V-27C.json"
        self.sample = self.source.parent / entry["file"]
        self.sample.parent.mkdir(parents=True)
        self.sample.write_bytes(data)
        self.source.write_text(json.dumps(self.record))
        # A decoy in the previously inferred location must never be used.
        self.wrong_sample = (tran / "samples-long/tt-1.800V-27C.json").read_bytes()
        decoy = self.source.parent / "samples-long-ib10u-tt-rerun/tt-1.800V-27C.json"
        decoy.parent.mkdir()
        decoy.write_bytes(self.wrong_sample)
        self.out = self.tmp / "xcheck.json"
        self.argv = [
            "--long", "--t-suffix=-ib10u-tt-rerun",
            "--corner", str(HERE / "corners/tt-1.800V-27C.json"),
            "--b-side", str(HERE / "xcheck-sides-long-ib10u-tt/bx-tt-1.800V-27C.json"),
            "--record", str(self.out),
        ]

    def invoke(self):
        with mock.patch.object(xcheck, "REPO", self.tmp), mock.patch.dict(xcheck.T_RECORDS), \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()) as err:
            code = xcheck.main(self.argv)
            return code, err.getvalue()

    def test_named_run_uses_record_index_and_recovers_the_indexed_sndr(self):
        code, err = self.invoke()
        self.assertEqual(code, 0, err)
        derived = json.loads(self.out.read_text())
        entry = derived["corners"][0]
        self.assertEqual(entry["t_samples_file"], str(self.sample.relative_to(self.tmp)))
        self.assertEqual(entry["t_samples_sha256"], xcheck.sha256(self.sample))
        self.assertEqual(derived["t_record_sha256"], xcheck.sha256(self.source))
        self.assertAlmostEqual(entry["legs"]["sndr_inband_3db"]["t"], 79.35, places=2)

    def test_replaced_samples_are_refused_before_cross_check(self):
        self.sample.write_bytes(self.wrong_sample)
        code, err = self.invoke()
        self.assertEqual(code, 1)
        self.assertIn("SHA-256 does not match", err)
        self.assertFalse(self.out.exists())

    def test_uncovered_corner_has_no_indexed_sample(self):
        corner = run.load_corner(HERE / "corners/ss-1.620V-125C.json")
        self.assertIsNone(xcheck.indexed_sample(self.source, self.record, corner))


if __name__ == "__main__":
    unittest.main()
