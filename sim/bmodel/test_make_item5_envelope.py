"""Tests for the item-5 envelope generator (issue #419). Run:
python3 -I -m unittest discover -s sim/bmodel -p 'test_*.py'

The envelope is a provenance document, so a reviewer re-deriving its hashes
should not need the B-model's numeric stack: #418 swapped the generator's
own `hashlib` helper for `xcheck.sha256`, and `xcheck` imports numpy at
module scope (as do `run`, `model` and `sndr` on the way there), so on a
numpy-less host the generator died at import before reaching any of its
own guards. These cases need only the standard library themselves, so they
run on such a host too; the one that takes numpy away does so with `-S`
(no `site`, hence no site-packages) rather than by trusting the host.
"""
import contextlib
import io
import pathlib
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

import make_item5_envelope

HERE = pathlib.Path(__file__).resolve().parent
REPO = make_item5_envelope.REPO
SCRIPT = HERE / "make_item5_envelope.py"
COMMITTED = HERE / "item5-model-run.json"


class StdlibOnly(unittest.TestCase):
    """The generator runs, and reaches its own guards, with the standard
    library alone."""

    @staticmethod
    def run_without_site(*args):
        return subprocess.run([sys.executable, "-I", "-S", *map(str, args)],
                              capture_output=True, text=True, cwd=REPO)

    def test_generator_reaches_its_overwrite_guard_without_numpy(self):
        # The fixture check comes first: a numpy that stays importable
        # under -I -S would let the unfixed generator pass this case too.
        probe = self.run_without_site("-c", "import numpy")
        self.assertNotEqual(0, probe.returncode,
                            "numpy is importable under -I -S; this case proves nothing")
        self.assertIn("No module named 'numpy'", probe.stderr)

        proc = self.run_without_site(SCRIPT)
        self.assertEqual(1, proc.returncode, proc.stderr)
        self.assertIn("refusing to overwrite", proc.stderr)
        self.assertIn("delete it first for a regeneration", proc.stderr)
        self.assertNotIn("Traceback", proc.stderr)
        self.assertNotIn("ModuleNotFoundError", proc.stderr)


class Regeneration(unittest.TestCase):
    """Swapping the hash helper must not move a single hash."""

    def test_regeneration_is_byte_identical_to_the_committed_envelope(self):
        committed = COMMITTED.read_bytes()
        with tempfile.TemporaryDirectory() as td:
            target = pathlib.Path(td) / "item5-model-run.json"
            with mock.patch.object(make_item5_envelope, "ENVELOPE", target), \
                    contextlib.redirect_stdout(io.StringIO()):
                make_item5_envelope.main()
            self.assertEqual(committed, target.read_bytes())
        self.assertEqual(committed, COMMITTED.read_bytes(),
                         "a regeneration must never touch the committed envelope")
