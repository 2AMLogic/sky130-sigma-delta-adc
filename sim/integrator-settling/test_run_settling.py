"""Tests for the integrator-settling runner's result-admission paths. Run:
python3 -I -m unittest discover -s sim/integrator-settling -p 'test_*.py'

No fleet, no ngspice, no klt: `run_klt` and `require_pinned_stamp` are patched and the
runner's HERE / .partials are redirected into a temporary directory, so the
committed record.json is never read or written. `shas()` is NOT patched — the
real request and deck files are copied into the temporary HERE, so the
.partials hash gate is exercised as written.

The harness itself is `sim/runner_test_common.py`, shared with the
charge-injection bench; this module binds it to this bench and keeps the
bench-specific gates below.

What is pinned here (issue #94): a variant requested in this invocation whose
submit fails is never served from .partials/ — the run refuses with exit 1 and
writes no record — while reuse of a partial for a variant *not* requested this
invocation still works.
"""
import hashlib
import json
import pathlib
import sys
import unittest

HERE = pathlib.Path(__file__).resolve().parent
# `sim/` is not on sys.path under `python3 -I`: isolated mode drops CWD and
# PYTHONPATH, and `discover -s sim/integrator-settling` puts only the bench
# directory there. The runner inserts it in load_runner() below, which is too
# late for this import.
sys.path.insert(0, str(HERE.parent))

import runner_test_common as rtc                                    # noqa: E402

RUNNER = rtc.load_runner("run_settling_under_test", HERE / "run_settling.py")
SC = sys.modules["settling_common"]   # put on sys.path by run_settling.py above
KEYS, GRID_POINTS = SC.KEYS, SC.GRID_POINTS
CORNER_IDS = tuple(f"{p}/{v:.3f}V/{t:g}C" for p, v, t in SC.grid_corner_keys())
NOMINAL_ID = "tt/1.800V/27C"


def measured_corners(n=GRID_POINTS, status="pass", err_phase=1.2e-5):
    """A simulated grid: one entry per point, every measurement with a value."""
    out = {}
    for cid in CORNER_IDS[:n]:
        c = {"status": status}
        c.update({k: 1.0 for k in KEYS})
        c["err_phase"] = err_phase
        c["diagnostics"] = []
        out[cid] = c
    return out


def report(v, corners=None, status="pass", job="job-0001", ibias_ua=5):
    corners = measured_corners() if corners is None else corners
    name = f"integrator_settling_{v}.cir"
    deck = (HERE / name).read_bytes().replace(b"ibias 5", f"ibias {ibias_ua:g}".encode())
    hashes = RUNNER.shas(v)
    rep = rtc.report(status, job, engine_version="ngspice-44",
                     netlist_sha256=hashlib.sha256(deck).hexdigest(),
                     netlist_closure=[{"path": path, "sha256": hashes[k]}
                                      for k, path in RUNNER.NETLISTS.items()])
    rep["provenance"] = {"klt_version": "fixture",
                         "pdk": {"name": rtc.PIN["variant"], "version": rtc.PIN["sources_stamp"]}}
    rep["corners"] = []
    for cid in corners:
        proc, supply, temp = cid.split("/")
        rep["corners"].append({
            "corner_id": cid, "process": proc, "supply_v": {"vdda": float(supply.rstrip("V"))},
            "temperature_c": float(temp.rstrip("C")),
        })
    return rep


class RunnerCase(rtc.RunnerCase):
    """The shared harness, bound to this bench's runner and inputs."""

    RUNNER = RUNNER
    BENCH = HERE
    VARIANTS = RUNNER.VARIANTS
    TMP_PREFIX = "test-run-settling-"
    ARGV0 = "run_settling.py"
    NGSPICE = "ngspice-44"
    GRID_POINTS = GRID_POINTS

    def deck_name(self, v):
        return f"integrator_settling_{v}.cir"

    def default_corners(self):
        return measured_corners()

    def partial_summary(self):
        s = super().partial_summary()
        s["worst_err_phase"] = [1.2e-5, CORNER_IDS[0]]
        return s

    def shas(self, v, **kw):
        return {**super().shas(v, **kw), "pdk_sources_stamp": rtc.PIN["sources_stamp"]}

    def partial_body(self, v, corners, passed):
        rep = report(v, corners, status="pass" if passed else "fail")
        return {**super().partial_body(v, corners, passed), **RUNNER.report_fields(rep)}


class FailedSubmitIsNotServedFromPartials(rtc.FailedSubmitRefusalTests, RunnerCase):
    REQUESTED = "int1"
    OTHER = "int2"
    REUSE_FMT = "{v}: reusing .partials/{v}.json"

    def test_both_submits_failing_refuses_both_variants(self):
        self.write_partial("int1")
        self.write_partial("int2")

        rc, out, err = self.run_main(["--record"], {})

        self.assertEqual(rc, 1)
        self.assertNoRecord()
        self.assertIn("REFUSE: no result for int1, int2", err)
        self.assertEqual(self.calls, ["int1", "int2"])


class NonRequestedVariantReuseIsUnchanged(RunnerCase):
    def test_variant_int2_reuses_the_saved_int1_partial(self):
        saved = self.write_partial("int1")

        rc, out, err = self.run_main(
            ["--variant", "int2"], {"int2": (report("int2"), measured_corners())})

        self.assertEqual(rc, 0, f"stdout={out!r} stderr={err!r}")
        self.assertIn("int1: reusing .partials/int1.json", out)
        self.assertIn("all variants complete; re-run with --record", out)
        self.assertEqual(self.calls, ["int2"], "int1 must not be re-submitted")
        # int2's fresh result is cached; int1's saved partial is untouched.
        fresh = json.loads((self.partials / "int2.json").read_text())
        self.assertEqual(fresh["remote"], {"job_id": "job-0001"})
        self.assertEqual(json.loads((self.partials / "int1.json").read_text()), saved)

    def test_non_requested_variant_with_a_stale_partial_is_not_reused(self):
        self.write_partial("int1", stale=True)

        rc, out, err = self.run_main(
            ["--variant", "int2"], {"int2": (report("int2"), measured_corners())})

        self.assertEqual(rc, 1)
        self.assertIn("ignoring stale .partials/int1.json", err)
        self.assertIn("REFUSE: no result for int1", err)

    def test_a_dead_grid_from_a_partial_still_fails_the_measurement_gate(self):
        dead = measured_corners()
        for c in dead.values():
            c["err_phase"] = None
        self.write_partial("int1", corners=dead)

        rc, out, err = self.run_main(
            ["--variant", "int2", "--record"], {"int2": (report("int2"), measured_corners())})

        self.assertEqual(rc, 1)
        self.assertIn("returned no err_phase", err)
        self.assertNoRecord()


class Probe(RunnerCase):
    def test_probe_with_no_report_exits_1_instead_of_raising(self):
        self.write_partial("int1")

        rc, out, err = self.run_main(["--probe", "int1"], {"int1": None})

        self.assertEqual(rc, 1)
        self.assertIn("REFUSE: no result for the int1 probe", err)
        self.assertEqual(out, "", "the saved partial's corners must not be printed")

    def test_probe_with_no_report_and_no_partial_exits_1(self):
        rc, out, err = self.run_main(["--probe", "int2"], {"int2": None})

        self.assertEqual(rc, 1)
        self.assertIn("REFUSE: no result for the int2 probe", err)

    def test_successful_probe_is_unaffected(self):
        one = {NOMINAL_ID: measured_corners(n=1)[CORNER_IDS[0]]}

        rc, out, err = self.run_main(
            ["--probe", "int1"], {"int1": (report("int1", one), one)})

        self.assertEqual(rc, 0, f"stderr={err!r}")
        self.assertIn(json.dumps(one, indent=2), out, "the probe prints its own corners")
        self.assertEqual(self.calls, ["int1"], "a probe runs only its own variant")
        self.assertFalse((self.partials / "int1.json").exists(),
                         "a probe must not write a partial")


class AssembledBias(RunnerCase):
    def test_grid_and_probe_stamp_the_bias_in_the_deck_and_record(self):
        for v in self.VARIANTS:
            self.write_partial(v)
        one = {NOMINAL_ID: measured_corners(n=1, status="fail", err_phase=0.02)[CORNER_IDS[0]]}
        submits = {f"{v}-2.5uA": (report(v, one, status="fail", ibias_ua=2.5), one)
                   for v in self.VARIANTS}
        rc, _, err = self.run_main(["--ibias-ua", "2.5", "--probe", "both", "--record"], submits)
        self.assertEqual(rc, 1, err)
        rec = self.record()
        self.assertEqual(rec["conditions"]["ibias_uA"], 2.5)
        self.assertIn("nominal probe only", rec["conditions"]["corner_set"])
        for v, result in rec["variants"].items():
            text = (HERE / self.deck_name(v)).read_text().replace("ibias 5", "ibias 2.5")
            self.assertEqual(result["deck_sha256"], hashlib.sha256(text.encode()).hexdigest())
            self.assertEqual(result["summary"]["err_phase_misses"], list(one))
            self.assertEqual(result["grid_request_sha256"], SC.sha256(HERE / f"request_{v}.json"))
            self.assertFalse((self.partials / f"{v}-2.5uA.json").exists())

    def test_five_microamp_partial_cannot_supply_half_bias_grid(self):
        self.write_partial("int1")
        submits = {"int2-2.5uA": (report("int2", ibias_ua=2.5), measured_corners())}
        rc, _, err = self.run_main(["--ibias-ua", "2.5", "--variant", "int2", "--record"], submits)
        self.assertEqual(rc, 1)
        self.assertIn("no result for int1", err)
        self.assertNoRecord()


class SingleStageReplay(RunnerCase):
    def replay(self):
        self.work.mkdir(exist_ok=True)
        rc, _, err = self.run_main(["--record", "--record-stage", "int2"], {})
        self.assertEqual(self.calls, [], "single-stage replay must never launch a grid")
        self.assertEqual(rc, 1, err)  # single-stage evidence is never a pass
        return err

    def update_partial(self, saved):
        (self.partials / "int2.json").write_text(json.dumps(saved))

    def test_completed_stage_is_recorded_with_its_execution_identity(self):
        saved = self.write_partial("int2")
        self.replay()
        rec = self.record()
        self.assertFalse(rec["pass"])
        self.assertEqual(rec["missing_stages"], ["int1"])
        self.assertEqual(rec["pdk_sources_stamp"], rtc.PIN["sources_stamp"])
        self.assertEqual(rec["variants"]["int2"], {**saved, "summary": {
            **saved["summary"], "err_phase_misses": []}})

    def test_partial_under_another_pdk_pin_is_not_replayed(self):
        saved = self.write_partial("int2")
        saved["pdk_sources_stamp"] = "open_pdks old"
        self.update_partial(saved)
        self.assertIn("ignoring stale", self.replay())
        self.assertNoRecord()

    def test_matching_cache_key_cannot_override_report_or_worker_pdk(self):
        for source in ("report", "worker"):
            with self.subTest(source=source):
                saved = self.write_partial("int2")
                if source == "report":
                    saved["provenance"]["pdk"]["version"] = "open_pdks old"
                else:
                    saved["remote"] = {"fleet": [{"job_id": "old-worker",
                                                   "worker_environment": {"pdk": {
                                                       "variant": rtc.PIN["variant"],
                                                       "stamp_text": "open_pdks old"}}}]}
                self.update_partial(saved)
                self.assertIn("PDK:", self.replay())
                self.assertNoRecord()

    def test_same_count_substitution_is_refused_on_replay(self):
        saved = self.write_partial("int2")
        row = saved["corners"].pop(NOMINAL_ID)
        saved["corners"]["tt/1.700V/27C"] = row
        for identity in saved["corner_identities"]:
            if identity[0] == NOMINAL_ID:
                identity[:] = ["tt/1.700V/27C", "tt", 1.7, 27]
        self.update_partial(saved)
        self.assertIn("45 requested corners", self.replay())
        self.assertNoRecord()

    def test_duplicate_report_corner_is_not_cached(self):
        corners = measured_corners()
        rep = report("int2", corners)
        rep["corners"][-1] = rep["corners"][0]
        rc, _, err = self.run_main(["--variant", "int2"], {"int2": (rep, corners)})
        self.assertEqual(rc, 1)
        self.assertIn("45 requested corners", err)
        self.assertFalse((self.partials / "int2.json").exists())


class CommittedRecordI129(unittest.TestCase):
    """The committed #129 settling record, against the #92 baseline.

    Issue #129's acceptance criterion: no corner that passed 1e-4 on the
    pre-change cell (`record-i92.json`) may fail on the changed cell. The
    records are append-only, so this is a read-only pin — it fails if either
    file is hand-edited or regenerated against a different cell than it
    names.
    """

    def setUp(self):
        rec = HERE / "record-i129.json"
        base = HERE / "record-i92.json"
        self.rec = json.loads(rec.read_text())
        self.base = json.loads(base.read_text())

    def _passing(self, rec, v):
        return {c for c, r in rec["variants"][v]["corners"].items()
                if r["status"] == "pass"}

    def test_int1_still_passes_every_corner(self):
        self.assertEqual(self.rec["variants"]["int1"]["summary"]["pass"], 45)
        self.assertEqual(self._passing(self.rec, "int1"), self._passing(self.base, "int1"))

    def test_int2_regresses_no_corner(self):
        """int2's residual is the comparator input cap (#147's family), not Sin."""
        before = self._passing(self.base, "int2")
        after = self._passing(self.rec, "int2")
        self.assertFalse(before - after,
                         f"{sorted(before - after)} passed on record-i92 and fail on "
                         "record-i129: the #129 change regressed settling")

    def test_the_record_names_the_cell_it_ran_on(self):
        import hashlib
        # record-i129.json was taken on the #129 cell -- main's HEAD netlist
        # when PR #268 merged (25a2735), sha256 00df9de0... The committed cell
        # has since moved on (#147's Sci/Scr PMOS halves merged on top), so the
        # old equality-to-HEAD check became the historical pin the record
        # READMEs describe: the committed sha256 is the marker, and it is
        # recoverable from git history at that commit if it must be re-derived.
        self.assertEqual(
            self.rec["integrator_netlist_sha256"],
            "00df9de0d8b62508719df5a1e8af02f9eb31fd1db44eda8b28cbb90b72003eda",
            "record-i129.json no longer names the #129 cell it was taken on")


class CommittedRecordI532(unittest.TestCase):
    """The committed assembled-bias settling record (issue #532).

    A read-only pin on `record-i532-2p5uA-cbffe78.json`: it is the 45-corner
    DR-002 grid of both load variants at the 2.5 uA each OTA sees in the
    assembled block, on the committed cell, and neither stage meets 1e-4 at
    any corner. It fails if the file is hand-edited, regenerated at another
    bias, or the committed decks or netlists move under it.
    """

    CORNERS = 45

    def setUp(self):
        import hashlib
        self.hashlib = hashlib
        self.rec = json.loads((HERE / "record-i532-2p5uA-cbffe78.json").read_text())
        self.probe = json.loads((HERE / "probe-i532-2p5uA-tt-cbffe78.json").read_text())
        self.five = json.loads((HERE / "record-i147.json").read_text())

    def test_the_record_is_the_assembled_bias_grid(self):
        self.assertEqual(self.rec["conditions"]["ibias_uA"], 2.5)
        self.assertEqual(self.rec["conditions"]["sample_after_phi2_midedge_ns"], 97.66)
        self.assertEqual(self.rec["pdk_pin"]["open_pdks_revision"],
                         self.five["pdk_pin"]["open_pdks_revision"])
        for name, path in (("integrator_netlist_sha256", "design/integrator/integrator.spice"),
                           ("ota_netlist_sha256", "design/ota/ota_fd.spice")):
            digest = self.hashlib.sha256((HERE.parents[1] / path).read_bytes()).hexdigest()
            self.assertEqual(self.rec[name], digest, f"{name} is not the committed {path}")
            self.assertEqual(self.rec[name], self.probe[name],
                             "the grid and the tt probe are not on the same cell")
        # ota_fd.spice has been byte-identical through every record; the
        # integrator cell took the #147/#129 merge after record-i147.json.
        self.assertEqual(self.rec["ota_netlist_sha256"], self.five["ota_netlist_sha256"])

    def test_five_microamp_counts_belong_to_the_historical_i147_cell(self):
        self.assertEqual(self.five["conditions"]["ibias_uA"], 5)
        self.assertEqual(self.five["integrator_netlist_sha256"],
                         "dee9bbd2e81531e0e1646ce22e395df78f7d161e84f45a614f3ad84ee486c90a")
        self.assertNotEqual(self.five["integrator_netlist_sha256"],
                            self.rec["integrator_netlist_sha256"])
        for stage, passes in (("int1", 45), ("int2", 12)):
            corners = self.five["variants"][stage]["corners"]
            self.assertEqual(len(corners), self.CORNERS)
            self.assertEqual(sum(p["err_phase"] <= 1e-4 for p in corners.values()), passes)

    def test_each_variant_ran_its_deck_at_half_bias(self):
        for v, result in self.rec["variants"].items():
            text = (HERE / f"integrator_settling_{v}.cir").read_text().replace("ibias 5", "ibias 2.5")
            self.assertEqual(result["deck_sha256"], self.hashlib.sha256(text.encode()).hexdigest())
            self.assertEqual(len(result["corners"]), self.CORNERS)

    def test_neither_stage_meets_1e4_at_any_corner(self):
        from make_request import ERR_MAX, IDEAL_TOL, RIPPLE_MAX
        for v, result in self.rec["variants"].items():
            errs = {c: r["err_phase"] for c, r in result["corners"].items()}
            self.assertTrue(all(e > ERR_MAX for e in errs.values()),
                            f"{v}: a corner passes 1e-4: "
                            f"{[c for c, e in errs.items() if e <= ERR_MAX]}")
            self.assertEqual(result["summary"]["pass"], 0)
            self.assertEqual(sorted(result["summary"]["err_phase_misses"]), sorted(errs))
            for r in result["corners"].values():
                self.assertLessEqual(r["end_ripple_rel"], RIPPLE_MAX)
                self.assertLessEqual(r["step_err_vs_ideal"], IDEAL_TOL)
                self.assertGreater(r["t_1e4"], 97.66e-9, f"{v}: a corner reaches 1e-4 inside the phase")

    def test_worst_residuals_on_the_merged_cell_at_assembled_bias(self):
        worst = max(r["err_phase"] for r in self.rec["variants"]["int1"]["corners"].values())
        self.assertGreater(worst, 1e-2)
        self.assertEqual(self.rec["variants"]["int1"]["summary"]["worst_err_phase"][1],
                         "fs/1.620V/-40C")
        self.assertGreater(
            max(r["err_phase"] for r in self.rec["variants"]["int2"]["corners"].values()), 0.25)

    def test_the_nominal_corner_reproduces_the_committed_probe(self):
        for v in self.rec["variants"]:
            grid = self.rec["variants"][v]["corners"]["tt/1.800V/27C"]
            probe = self.probe["variants"][v]["corners"]["tt/1.800V/27C"]
            self.assertEqual(grid["err_phase"], probe["err_phase"])
            self.assertEqual(grid["t_slew"], probe["t_slew"])
            self.assertEqual(self.rec["variants"][v]["deck_sha256"],
                             self.probe["variants"][v]["deck_sha256"])


if __name__ == "__main__":
    unittest.main()
