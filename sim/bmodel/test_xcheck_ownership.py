"""The T sample graded must be one the owning record indexes (PR #257 review)."""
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
REPO = HERE.parents[1]


class TestXcheckSampleIndexOwnership(unittest.TestCase):
    def test_current_owner_does_not_cover_a_sample_it_does_not_index(self):
        # A valid current record at the record path, a B side made from an
        # archived sample of another circuit: the record's netlist hash
        # matches, but it does not index that file.
        corner = HERE / "corners/tt-1.800V-27C.json"
        archived = xcheck.T_SAMPLES_DIRS[False] / "tt-1.800V-27C.json"
        owner = REPO / "sim/modulator-tran/record-c0p3-netlist430e.json"
        b = {"t_samples_sha256": xcheck.sha256(archived), "t_samples_file": "x"}
        with mock.patch.object(xcheck, "T_RECORDS", {False: owner}), \
                tempfile.TemporaryDirectory() as td:
            self.assertIn("indexes", xcheck.t_identity_mismatch(b, archived))
            td = pathlib.Path(td)
            with contextlib.redirect_stdout(io.StringIO()):
                run.main(["--xcheck", "--corner-file", str(corner),
                          "--t-samples", str(archived), "--out", str(td / "b.json")])
                xcheck.main(["--corner", str(corner), "--b-side", str(td / "b.json"),
                             "--record", str(td / "c.json")])
            entry = json.loads((td / "c.json").read_text())["corners"][0]
        self.assertIn("unavailable", entry)
        self.assertNotIn("legs", entry)


if __name__ == "__main__":
    unittest.main()
