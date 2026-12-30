"""Topology guards for the stage-one-only chopper experiment."""
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(HERE.parent))
from chop_fixture import BASE_MODULATOR, CHOP_MODULATOR, held_ota
from settling_common import join_continuations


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

    def test_held_fixture_drives_both_instances_of_swing_bench(self):
        body = (REPO / "sim/ota-swing/ota_swing.cir").read_text()
        for state, rail in (("straight", "vdda"), ("crossed", "0")):
            held = held_ota(body, state)
            self.assertIn('.include "../../design/ota/ota_chop.spice"', held)
            self.assertEqual(held.count(" 0 vdda vdda 0 ota_chop\n"), 2)
            for name in ("Xotaa", "Xotab"):
                self.assertIn(f"Lstate_{name} {name}.xch.sh {rail} 1e12", held)


if __name__ == "__main__":
    unittest.main()
