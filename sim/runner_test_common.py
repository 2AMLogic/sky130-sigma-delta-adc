"""Shared test harness for the `klt sim` bench runners.

Imported by the per-bench test modules (`sim/integrator-ci/test_run_ci.py`,
`sim/integrator-settling/test_run_settling.py`,
`sim/comparator-decision/test_run_decision.py`, `sim/test_settling_common.py`,
`sim/ota-gain/test_run_gain.py`, `sim/integrator-noise/test_run_noise.py`,
`sim/switch-probe/test_run_probe.py`, `sim/ota-swing/test_run_swing.py`,
`sim/modulator-tran/test_run_tran.py`,
`sim/integrator-ci/test_run_sampling.py`). The module name is
deliberately NOT `test_`-prefixed: neither
`python3 -I -m unittest discover -s sim -p 'test_settling*.py'` nor a
per-bench `discover -s sim/<bench> -p 'test_*.py'` may collect it, because
the classes here have no runner bound until a bench subclasses them.

`sim/` is not importable at module scope under `python3 -I`: isolated mode
drops the CWD and PYTHONPATH, and `discover` puts only its *start* directory
on `sys.path`. The benches' runners do `sys.path.insert(0, str(HERE.parent))`
themselves, but that happens inside `load_runner()`, too late for a top-of-file
import. Each bench test module therefore inserts `HERE.parent` on `sys.path`
itself before importing this one.

What lives here is the scaffold, not the rule. The admission rule has one
implementation (`sim/settling_common.py`); this is the one implementation of
the harness that asserts it, so a change to the rule no longer needs two
hand-synchronized test edits. Each bench still asserts the issue #94 rule
independently -- it binds `FailedSubmitRefusalTests` to its own variant pair
and refusal strings, and a runner that offers `--from-partials` binds
`FromPartialsTests` the same way -- and every bench-specific gate, derivation
and fixture check stays in its own bench's test module.

This is the test-side half of the consolidation `sim/settling_common.py` made
on the runner side for exactly these benches (issue #57).
"""
import contextlib
import importlib.util
import io
import json
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

SIM = pathlib.Path(__file__).resolve().parent

# The PDK pin the fake `require_pinned_stamp` hands back. Read from this
# module's own directory: `sim/pdk.json` is the same file the runners reach
# for as `RUNNER.REPO / "sim/pdk.json"`.
PIN = json.loads((SIM / "pdk.json").read_text())

# DR-002 full grid: 5 process x 3 Vdda x 3 T, in the runners' corner_id shape.
PROCESS = ("tt", "ss", "ff", "sf", "fs")
VDDA = ("1p620", "1p800", "1p980")
TEMP = ("m40", "27", "125")
CORNER_IDS = tuple(f"{p}_{v}_{t}" for p in PROCESS for v in VDDA for t in TEMP)


def load_runner(module_name, path):
    """Load a runner by path: a bench directory is not an importable name."""
    spec = importlib.util.spec_from_file_location(module_name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ---- shared fixture helpers (issue #212) --------------------------------
#
# The benches' hand-built corner fixtures shared three constructors that had
# already started to drift. One definition each, here; a bench binds its own
# `KEYS` and its own `CORNER_IDS` shape through thin wrappers in its test
# module, so no bench is retargeted onto another bench's corner ids.

def unmeasured(keys, status="fail", diagnostics=("batch_job_failed",)):
    """The shape a dead fleet job returns: an entry, but no measured values."""
    c = {"status": status}
    c.update({k: None for k in keys})
    c["diagnostics"] = list(diagnostics)
    return c


def corner_set(corner_ids, n, factory, **kwargs):
    """The first `n` corners of `corner_ids`, each built by `factory(**kwargs)`."""
    assert n <= len(corner_ids)
    return {cid: factory(**kwargs) for cid in corner_ids[:n]}


def call(fn, *args, **kw):
    """Run a gate, returning (verdict, stderr) -- the gates print on refusal."""
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        verdict = fn(*args, **kw)
    return verdict, err.getvalue()


def report(status="pass", job="job-0001", **extra_env):
    """A fake `klt sim` report: the `environment` block a fleet job hands back,
    plus any `extra_env` a bench's runner derives result fields from."""
    return {"status": status,
            "environment": {"engine_version": "ngspice-47", "engine_host": "fleet-node-1",
                            "remote": {"job_id": job}, **extra_env}}


def fake_klt_version(*a, **k):
    """What the harness answers a runner's `klt --version` with: no klt runs."""
    return subprocess.CompletedProcess(a, 0, stdout="klt 0.0.0-test\n", stderr="")


class RunnerCase(unittest.TestCase):
    """Runs main() against a temporary HERE with run_klt / require_pinned_stamp patched.

    No fleet, no ngspice, no klt: `run_klt` and `require_pinned_stamp` are
    patched, and so is the `klt --version` a runner asks for when it builds a
    record. `shas()` is NOT faked: the real request and deck files are copied
    into the temporary HERE, so the .partials hash gate is exercised as written.

    A bench binds the knobs. Class attributes: `RUNNER` (the module under
    test), `BENCH` (the directory the real inputs are copied from), `MK` (the
    bench's `make_request` module, if it has one), `VARIANTS`, `RECORD_NAME`,
    `TMP_PREFIX`, `ARGV0`, `NGSPICE`, `GRID_POINTS`. Hooks: `deck_name()`,
    `default_corners()`, and -- where a bench needs more -- `input_names()`,
    `partial_summary()`, `partial_name()`, `submit_tag()`, `shas()`,
    `patch_here()` and `patch_extra()`.
    """

    maxDiff = None

    RUNNER = None          # the runner module under test
    BENCH = None           # the bench directory holding the committed inputs
    MK = None              # the bench's make_request module: its HERE follows the runner's
    VARIANTS = ()          # the variants a bare `--record` run submits
    RECORD_NAME = "record.json"   # what a bare `--record` run writes
    TMP_PREFIX = "test-runner-"
    ARGV0 = "runner.py"
    NGSPICE = "ngspice-47"
    GRID_POINTS = 45       # DR-002 full grid, as a cached partial reports it

    # ---- per-bench knobs -------------------------------------------------

    def deck_name(self, v):
        """The deck filename for variant `v`, relative to BENCH."""
        raise NotImplementedError

    def default_corners(self):
        """The corner dict `write_partial()` caches when it is given none."""
        raise NotImplementedError

    def input_names(self):
        """Filenames copied BENCH -> temporary HERE, so shas() stays real."""
        for v in self.VARIANTS:
            yield f"request_{v}.json"
            yield self.deck_name(v)

    def partial_summary(self):
        """The `summary` block of a cached partial."""
        n = self.GRID_POINTS
        return {"corner_count": n, "pass": n, "fail": 0}

    def partial_body(self, v, corners, passed):
        """A cached partial for variant `v`, minus the sha fields."""
        return {"summary": self.partial_summary(),
                "corners": corners,
                "pass": passed,
                "ngspice": self.NGSPICE,
                "engine_host": "fleet-node-0",
                "remote": {"job_id": f"job-earlier-{v}"}}

    def partial_name(self, v, **kw):
        """The filename variant `v`'s partial is cached under."""
        return f"{v}.json"

    def submit_tag(self, v):
        """The run_klt tag variant `v` is submitted under."""
        return v

    @contextlib.contextmanager
    def patch_here(self):
        """Point the runner -- and its make_request module, when bound -- at the
        temporary bench directory, for shas()."""
        with contextlib.ExitStack() as st:
            st.enter_context(mock.patch.object(self.RUNNER, "HERE", self.here))
            if self.MK is not None:
                st.enter_context(mock.patch.object(self.MK, "HERE", self.here))
            yield

    def shas(self, v, **kw):
        """The hashes load_partial() demands, computed with the real helper."""
        with self.patch_here():
            return self.RUNNER.shas(v)

    def patch_extra(self, stack):
        """Bench-specific context managers entered for every run_main()."""

    # ---- the harness -----------------------------------------------------

    def setUp(self):
        self.tmp = pathlib.Path(tempfile.mkdtemp(prefix=self.TMP_PREFIX))
        self.addCleanup(lambda: shutil.rmtree(self.tmp, ignore_errors=True))
        self.here = self.tmp / "bench"
        self.here.mkdir()
        for name in self.input_names():                 # real inputs: real shas()
            (self.here / name).write_bytes((self.BENCH / name).read_bytes())
        self.partials = self.here / ".partials"
        self.work = self.tmp / "work"
        self.work.mkdir()
        self.calls = []
        self.kwargs = []

    def write_partial(self, v, corners=None, passed=True, stale=False, **kw):
        """Cache a partial for `v`; `stale=True` breaks its deck hash."""
        self.partials.mkdir(exist_ok=True)
        d = {**self.partial_body(
                 v, self.default_corners() if corners is None else corners, passed),
             **self.shas(v, **kw)}
        if stale:
            d["deck_sha256"] = "0" * 64
        (self.partials / self.partial_name(v, **kw)).write_text(
            json.dumps(d, indent=2) + "\n")
        return d

    def write_all_partials(self, stale=None):
        """Cache every variant, so only a failed submit can refuse the run."""
        for v in self.VARIANTS:
            self.write_partial(v, stale=(v == stale))

    def run_main(self, argv, submits):
        """main() with argv; `submits` maps run_klt tag -> its return value."""
        def fake_run_klt(request_path, probe, tmpdir, tag, probe_path, **kw):
            self.calls.append(tag)
            self.kwargs.append(kw)
            return submits.get(tag)

        out, err = io.StringIO(), io.StringIO()
        with contextlib.ExitStack() as st:
            st.enter_context(self.patch_here())
            st.enter_context(mock.patch.object(self.RUNNER, "PARTIALS", self.partials))
            st.enter_context(mock.patch.object(
                self.RUNNER, "ARTIFACTS", self.here / ".artifacts"))
            st.enter_context(mock.patch.object(
                self.RUNNER, "require_pinned_stamp",
                lambda pin, root: (pathlib.Path("/fake/pdk"), PIN["sources_stamp"])))
            st.enter_context(mock.patch.object(self.RUNNER, "run_klt", fake_run_klt))
            st.enter_context(mock.patch.object(
                self.RUNNER.tempfile, "mkdtemp", lambda *a, **k: str(self.work)))
            if hasattr(self.RUNNER, "subprocess"):     # `klt --version`, on a record
                st.enter_context(mock.patch.object(
                    self.RUNNER.subprocess, "run", fake_klt_version))
            self.patch_extra(st)
            st.enter_context(mock.patch.object(sys, "argv", [self.ARGV0, *argv]))
            st.enter_context(contextlib.redirect_stdout(out))
            st.enter_context(contextlib.redirect_stderr(err))
            rc = self.RUNNER.main()
        return rc, out.getvalue(), err.getvalue()

    def record(self, name=None):
        """The record `name` (default `RECORD_NAME`), parsed."""
        return json.loads((self.here / (self.RECORD_NAME if name is None else name))
                          .read_text())

    def assertNoRecord(self, name=None):
        name = self.RECORD_NAME if name is None else name
        self.assertFalse((self.here / name).exists(),
                         f"{name} was written from a run that should have refused")


class FailedSubmitRefusalTests:
    """The issue #94 rule, as test methods a bench binds to its own variants.

    A plain mixin, NOT a TestCase: importing it into a bench's test module
    must not get it collected and run with no runner bound. Each bench mixes
    it into its own `RunnerCase` subclass.

    The rule: a variant requested in this invocation whose submit fails is
    never served from .partials/ -- the run refuses with exit 1 and writes no
    record -- while reuse of a partial for a variant *not* requested this
    invocation still works.

    Knobs: `REQUESTED` is the variant submitted and made to fail; `OTHER` is a
    variant not requested this invocation, whose partial must still be reused.
    `REUSE_FMT` and `REFUSE_FMT` are that runner's own two lines (`{v}` is the
    variant, `{partial}` its partial's filename).
    """

    REQUESTED = None
    OTHER = None
    REUSE_FMT = "{v}: reusing {partial}"
    REFUSE_FMT = "REFUSE: no result for {v}"

    def test_requested_variant_with_failed_submit_refuses_despite_matching_partial(self):
        self.write_all_partials()
        partial = self.partial_name(self.REQUESTED)
        tag = self.submit_tag(self.REQUESTED)
        before = (self.partials / partial).read_text()

        rc, out, err = self.run_main(["--variant", self.REQUESTED, "--record"], {tag: None})

        self.assertEqual(rc, 1)
        self.assertNoRecord()
        self.assertIn("not falling back to a local grid or to .partials/", err)
        self.assertIn(self.REFUSE_FMT.format(v=self.REQUESTED), err)
        self.assertNotIn("falling back to the saved", out + err)
        # A variant not requested this time still comes from its partial ...
        self.assertIn(self.REUSE_FMT.format(v=self.OTHER,
                                            partial=self.partial_name(self.OTHER)), out)
        # ... and the failed one's partial is left on disk to re-run into.
        self.assertEqual((self.partials / partial).read_text(), before)
        self.assertEqual(self.calls, [tag])

    def test_stale_partial_with_failed_submit_also_refuses(self):
        self.write_all_partials(stale=self.REQUESTED)

        rc, _, err = self.run_main(
            ["--variant", self.REQUESTED, "--record"], {self.submit_tag(self.REQUESTED): None})

        self.assertEqual(rc, 1)
        self.assertNoRecord()
        self.assertIn(self.REFUSE_FMT.format(v=self.REQUESTED), err)

    def test_record_name_variant_is_not_written_either(self):
        self.write_all_partials()

        rc, _, err = self.run_main(
            ["--variant", self.REQUESTED, "--record", "--record-name", "record-retry.json"],
            {self.submit_tag(self.REQUESTED): None})

        self.assertEqual(rc, 1)
        self.assertNoRecord("record-retry.json")


class FromPartialsTests:
    """`--from-partials` and the append-only `--record`, as test methods.

    A plain mixin, NOT a TestCase, for the same reason as
    `FailedSubmitRefusalTests`. Mix it into a bench whose runner offers
    `--from-partials`: the rule lives in `sim/settling_common.py` -- nothing
    is submitted, the record is assembled from sha-matching cached partials
    only (a missing or stale one refuses rather than being invented), and an
    existing record is never overwritten.

    Knob: `REQUESTED` is the variant whose partial is withheld or made stale.
    """

    REQUESTED = None

    def test_assembles_without_submitting_anything(self):
        self.write_all_partials()

        rc, _, err = self.run_main(["--from-partials", "--record"], {})

        self.assertEqual(rc, 0, f"stderr={err!r}")
        self.assertEqual(self.calls, [], "--from-partials must submit nothing")
        assembled_from = self.record()["assembled_from"]
        self.assertIn("cached .partials/", assembled_from)
        self.assertIn("nothing was submitted", assembled_from)

    def test_a_missing_partial_refuses_rather_than_inventing_one(self):
        self.write_all_partials()
        (self.partials / self.partial_name(self.REQUESTED)).unlink()

        rc, _, err = self.run_main(["--from-partials", "--record"], {})

        self.assertEqual(rc, 1)
        self.assertIn(f"no cached partial for {self.REQUESTED}", err)
        self.assertNoRecord()
        self.assertEqual(self.calls, [])

    def test_a_stale_partial_refuses(self):
        """The hash gate still applies: a deck change invalidates the cache."""
        self.write_all_partials(stale=self.REQUESTED)

        rc, _, err = self.run_main(["--from-partials", "--record"], {})

        self.assertEqual(rc, 1)
        self.assertIn("ignoring stale", err)
        self.assertIn(f"no cached partial for {self.REQUESTED}", err)
        self.assertNoRecord()

    def test_variant_is_rejected_with_from_partials(self):
        rc, _, err = self.run_main(["--from-partials", "--variant", self.REQUESTED], {})

        self.assertEqual(rc, 2)
        self.assertIn("--variant has no meaning", err)
        self.assertEqual(self.calls, [])

    def test_an_existing_record_is_never_overwritten(self):
        (self.here / self.RECORD_NAME).write_text("{}\n")

        rc, _, err = self.run_main(["--record"], {})

        self.assertEqual(rc, 2)
        self.assertIn("records are append-only", err)
        self.assertEqual(self.calls, [], "nothing is submitted once the record exists")
        self.assertEqual((self.here / self.RECORD_NAME).read_text(), "{}\n")
