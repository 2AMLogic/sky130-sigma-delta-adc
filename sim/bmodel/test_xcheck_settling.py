"""Replay the recorded assembled-bias comparison against its seven DR-002 anchors."""
import json
from pathlib import Path
import unittest

from xcheck_settling import compare

HERE = Path(__file__).resolve().parent


class AssembledBiasReplay(unittest.TestCase):
    def test_seven_anchor_replay_uses_fixed_step_gains_for_both_stages(self):
        bench = HERE.parent / "integrator-settling"
        grid_path = bench / "record-i532-2p5uA-cbffe78.json"
        grid = json.loads(grid_path.read_text())["variants"]
        recorded = json.loads((HERE / "xcheck-settling-i532-2p5uA-cbffe78.json").read_text())
        replay = compare(grid_path, nominal_only=False)["corners"]
        self.assertEqual(replay.keys(), recorded["corners"].keys())
        self.assertEqual(len(replay), 7)
        for corner, row in replay.items():
            with self.subTest(corner=corner):
                expected = recorded["corners"][corner]
                gains = row["stage_transfer_int1_int2"]
                self.assertEqual(gains, expected["stage_transfer_int1_int2"])
                for stage, gain in zip(("int1", "int2"), gains, strict=True):
                    p = grid[stage]["corners"][corner]
                    # The voltages in the fleet receipt are rounded.
                    self.assertAlmostEqual(gain, (p["vod_phase"] - p["vod_pre"]) / p["step_dv"],
                                           delta=1e-6)
                verdict = row["before"]["sndr_verdict"]
                self.assertEqual(row["after"]["sndr_verdict"], verdict)
                self.assertEqual(verdict, expected["after"]["sndr_verdict"])
                self.assertAlmostEqual(row["after"]["b_seed1_sndr_db"],
                                       expected["after"]["b_seed1_sndr_db"], places=6)
