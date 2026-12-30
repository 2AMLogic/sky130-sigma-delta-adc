"""Topology guards for the stage-one-only chopper experiment."""
from pathlib import Path
import sys
import unittest
from unittest import mock
from types import SimpleNamespace

import numpy as np

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(HERE.parent))
from chop_fixture import BASE_MODULATOR, CHOP_MODULATOR, held_ota, verify_measurements
from settling_common import join_continuations
import run_held_noise as held
import run_chop_probe as probe


def cells(path):
    lines = join_continuations((REPO / path).read_text())
    definitions = {}
    for line in lines:
        words = line.split()
        if not words or words[0].startswith("*"):
            continue
        if words[0] == ".subckt":
            name = words[1]
            definitions[name] = [words[2:]]
        elif words[0] != ".ends":
            definitions[name].append(words)
    return definitions


class FirstStageCircuit(unittest.TestCase):
    def test_only_stage_one_uses_the_candidate(self):
        baseline = cells(BASE_MODULATOR)
        candidate = cells(CHOP_MODULATOR)
        top = baseline["modulator"]
        first = next(stmt for stmt in top if stmt[0] == "xi1")
        self.assertEqual(first[-1], "integrator")
        first[-1] = "integrator_chop"
        self.assertEqual(top, candidate["modulator_chop"])
        for name in ("clkgen", "integrator"):
            self.assertEqual(baseline[name], candidate[name])

    def test_input_switches_feedback_capacitors_and_ports_are_preserved(self):
        base = cells(BASE_MODULATOR)["integrator"]
        ota = next(stmt for stmt in base if stmt[0] == "xota")
        self.assertEqual(ota[-1], "ota_fd")
        ota[-1:] = ["phi1", "phi1b", "phi2", "phi2b", "ota_chop"]
        candidate = cells(CHOP_MODULATOR)["integrator_chop"]
        self.assertEqual(base, candidate)

    def test_standalone_fixtures_bind_the_assembled_circuit(self):
        candidate = cells(CHOP_MODULATOR)
        for file in ("design/integrator/integrator_chop.spice", "design/ota/ota_chop.spice"):
            for name, body in cells(file).items():
                self.assertEqual(body, candidate[name], name)

    def test_slave_reads_a_buffer_separate_from_master_feedback(self):
        devices = {row[0]: row for row in cells(CHOP_MODULATOR)["chop_clock"][1:]}
        self.assertEqual(devices["XMFN"][1:4], ["mh", "phi1", "m"])
        for name in ("XMDP", "XMDN"):
            self.assertEqual(devices[name][1:3], ["mdrive", "mb"])
        for name in ("XSIP", "XSIN"):
            self.assertEqual((devices[name][1], devices[name][3]), ("sh", "mdrive"))

    def test_held_fixture_drives_both_instances_of_swing_bench(self):
        body = (REPO / "sim/ota-swing/ota_swing.cir").read_text()
        for state, rail in (("straight", "vdda"), ("crossed", "0")):
            held = held_ota(body, state)
            self.assertIn('.include "../../design/ota/ota_chop.spice"', held)
            self.assertEqual(held.count(" 0 vdda vdda 0 ota_chop\n"), 2)
            for name in ("Xotaa", "Xotab"):
                self.assertIn(f"Lstate_{name} {name}.xch.sh {rail} 1e12", held)


class ClockedNoiseFixture(unittest.TestCase):
    def test_pulse_average_preserves_only_the_baseband_residual(self):
        def circuit(src, candidate, experiment, group, sign, frozen, reverse):
            return sign, frozen, reverse

        def trace(directory, body, lib, count, candidate, frozen, step):
            sign, _, reverse = body
            times = (np.arange(count) + 0.25) * probe.TPER
            phases = np.ones(count) if frozen else (np.arange(count) % 2 == reverse)
            gain = 1.0 if frozen else (0.01 + (-1.0 if reverse else 1.0))
            charge = (times >= probe.PULSE_AT) * sign * probe.OFFSET * gain
            return probe.Trace(times, charge, {probe.PHASES[0]: 1.8 * phases}, None, 0, "fixture")

        args = SimpleNamespace(group="pair", max_step_ns=0.5)
        with mock.patch.object(probe, "circuit", circuit), mock.patch.object(probe, "run_trace", trace):
            result = probe.pulse_transfer(None, {}, None, args)
        for window in result["finite_kernel"].values():
            self.assertAlmostEqual(window["min_reduction_dB"], 40.0)

    def test_each_image_resolves_both_grading_sidebands(self):
        _, req = held.inputs(1, "straight", 1)
        self.assertEqual(req["analysis"]["args"], "v(nqci1) Vinp lin 81 2540000 2580000 1")
        bands = {m["name"]: m["noise"]["band_hz"] for m in req["measurements"]}
        for mech in ("flicker", "thermal"):
            self.assertEqual(bands[f"{mech}_lower"], [2540000, 2560000 - held.F0_HZ])
            self.assertEqual(bands[f"{mech}_upper"], [2560000 + held.F0_HZ, 2580000])

    def test_chop_must_change_between_loaded_apertures(self):
        def crossings(times):
            return {"crossings": {"times": [v * 1e-9 for v in times], "truncated": False}}
        m = {"polarity_edges": crossings([140, 340]), "polarity_separation": {"value": 0.99},
             "p_ana": {"value": 0.8e-3}}
        widths = {}
        for k, (rise, fall) in held.bench.CROSS_KEYS.items():
            m[rise], m[fall] = crossings([10, 210, 410]), crossings([100, 300, 500])
            widths[k] = {"width_s": 90e-9}
        ref = {"p_ana_W": 0.77e-3, "aperture": {"phi2_loaded_widths": widths}}
        row = {"m": m}
        self.assertAlmostEqual(held.clock_result(row, ref)["apertures"]["phi2_cond"]["width_s"], 90e-9)
        for bad in ([50, 340], [140], [120, 140, 340]):
            m["polarity_edges"] = crossings(bad)
            with self.assertRaises(ValueError):
                held.clock_result(row, ref)


class SimulationIdentity(unittest.TestCase):
    def setUp(self):
        self.key = "tt/1.800V/27C"
        self.corner = {"process": "tt", "supply_v": {"vdda": 1.8}, "temperature_c": 27}
        self.request = {"corners": {"units": [self.corner]}, "measurements": [{"name": "gain"}]}
        self.report = {"status": "fail", "corners": [{**self.corner, "corner_id": self.key, "status": "fail"}]}
        self.data = {self.key: {"gain": 0.5, "diagnostics": []}}

    def test_physical_limit_miss_retains_its_measurements(self):
        verify_measurements(self.report, self.data, self.request, False)

    def test_wrong_corner_short_run_and_error_refuse(self):
        self.report["corners"][0]["process"] = "ss"
        with self.assertRaises(ValueError):
            verify_measurements(self.report, self.data, self.request, False)
        self.report["corners"][0].update(process="tt", status="error")
        with self.assertRaises(ValueError):
            verify_measurements(self.report, self.data, self.request, False)
        self.report["corners"][0]["status"] = "pass"
        self.data[self.key]["gain"] = None
        with self.assertRaises(ValueError):
            verify_measurements(self.report, self.data, self.request, False)

    def test_mc_requires_each_sample_and_the_requested_population(self):
        mc = {"n": 2, "seed": 5, "vary": "mismatch", "seed_scope": "point"}
        self.request["monte_carlo"] = mc
        self.report["environment"] = {"monte_carlo": dict(mc)}
        self.report["corners"] = [{**self.corner, "corner_id": self.key + f"/mc{i}", "status": "pass",
                                   "monte_carlo": {"sample_index": i}} for i in range(2)]
        data = {c["corner_id"]: self.data[self.key] for c in self.report["corners"]}
        verify_measurements(self.report, data, self.request, False)
        self.report["environment"]["monte_carlo"]["seed"] += 1
        with self.assertRaises(ValueError):
            verify_measurements(self.report, data, self.request, False)
        self.report["environment"]["monte_carlo"]["seed"] = mc["seed"]
        self.report["corners"][1]["monte_carlo"]["sample_index"] = 0
        with self.assertRaises(ValueError):
            verify_measurements(self.report, data, self.request, False)


if __name__ == "__main__":
    unittest.main()
