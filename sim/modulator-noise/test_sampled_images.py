"""Closed-form checks on the one-sided image sum and phase assignments."""
import sys
from pathlib import Path
import unittest

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import run_sampled_images as sim


class ImageSum(unittest.TestCase):
    def test_white_source_has_one_direct_term_and_two_sides_per_image(self):
        # Above 2.5 fs + BW and below 3 fs - BW, the positive spectrum has
        # two ordinary image pairs or three half-integer image pairs.
        fs = sim.lm.FS_HZ
        grid = np.geomspace(1.0, 2.75 * fs, 90)
        ones = np.ones_like(grid)
        direct, ordinary = sim.image_weights(grid, 1, 0.5, 1, False)
        zero, alternating = sim.image_weights(grid, 1, 0.5, 1, True)
        self.assertEqual(float(zero @ ones), 0.0)
        direct_power = direct @ ones
        self.assertGreater(direct_power, 0)
        self.assertAlmostEqual(ordinary @ ones / direct_power, 4.0, places=12)
        self.assertAlmostEqual(alternating @ ones / direct_power, 6.0, places=12)

    def test_bandlimited_slow_source_moves_out_of_the_band(self):
        grid = np.geomspace(1.0, 2 * sim.lm.BW_HZ, 100)
        direct, ordinary = sim.image_weights(grid, 1, 0.5, 1, False)
        _, alternating = sim.image_weights(grid, 1, 0.5, 1, True)
        self.assertGreater(np.sum(direct), 0)
        self.assertEqual(np.sum(ordinary) + np.sum(alternating), 0.0)

    def test_spectrum_with_missing_interior_bins_is_rejected(self):
        incomplete = {"variables": [{"name": "frequency"}, {"name": "onoise_spectrum"}],
                      "points": [[sim.F_LO, 1e-9], [sim.F_HI, 1e-12]]}
        with self.assertRaisesRegex(ValueError, "incomplete"):
            sim.collect_spectra(incomplete)

    def test_shared_and_switch_sources_keep_separate_identities(self):
        for group, cell in [("pair", "xi1.xota.xm1"), ("sinks", "xi1.xota.xmn2"),
                            ("sources", "xi1.xota.xmp2"), ("cascodes", "xi1.xota.xmpc1"),
                            ("commutators", "xi1.xota.xo2p"), ("shared_bias", "xi2.xota.xmb1"),
                            ("other", "xi2.xota.xm1"), ("other", "xi1.xota.xch.xm1")]:
            self.assertEqual(sim.source_group(f"onoise.m.xmod.{cell}.model.id"), group)


if __name__ == "__main__":
    unittest.main()
