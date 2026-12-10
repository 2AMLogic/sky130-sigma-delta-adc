"""Fixture tests for the issue #143 resize screen. Run:
python3 -I -m unittest discover -s sim/integrator-noise -p 'test_*.py'

No fleet, no ngspice, no klt: the netlist rewriting, the per-device
per-mechanism parsing and the first-stage projection are checked on
hand-built inputs, and the committed screen-i143.json and the committed
candidate netlist are read the way sim/integrator-noise's other tests read a
record.
"""
import json
import math
import pathlib
import sys
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
import run_noise as rn
import screen_resize as sr
import settling_common as sc


class CommittedGeometry(unittest.TestCase):
    def test_every_committed_device_follows_the_diffusion_rule(self):
        """The rule a candidate's ad/as/pd/ps/nrd/nrs are re-derived with is
        the one the committed netlist was generated with, device by device."""
        inst = sr.ota_instances()
        self.assertGreaterEqual(len(inst), 23)
        for name, t in inst.items():
            if "W" not in t or "ad" not in t:      # MOSFETs only; R and C carry no diffusion
                continue
            w = float(t["W"])
            for key, value in sr.diffusion(w).items():
                self.assertAlmostEqual(float(t[key]), value, delta=abs(value) * 1e-6, msg=f"{name} {key}")


class CandidateNetlist(unittest.TestCase):
    def test_the_base_is_the_committed_text(self):
        self.assertEqual(sr.candidate_netlist({}), "\n".join(
            sc.join_continuations((sr.REPO / "design/ota/ota_fd.spice").read_text())) + "\n")

    def test_only_the_named_instances_change(self):
        before = sc.join_continuations((sr.REPO / "design/ota/ota_fd.spice").read_text())
        after = sr.candidate_netlist({"XM1": (64.0, 0.5)}).splitlines()
        self.assertEqual(len(after), len(before))
        changed = [b for a, b in zip(before, after) if a != b]
        self.assertEqual(len(changed), 1)
        self.assertTrue(changed[0].startswith("XM1 fa inp tail vssa sky130_fd_pr__nfet_01v8 "))
        self.assertIn(" L=0.5 W=64 ", changed[0])
        self.assertIn(" ad=18.56 as=18.56 pd=128.58 ps=128.58 nrd=0.00453125 ", changed[0])
        self.assertTrue(after[-1].startswith(".ends"))

    def test_scaled_keeps_the_current_density_and_widened_the_channel_length(self):
        inst = sr.ota_instances()
        pair = sr.scaled(sr.PAIR, 4.0, inst)
        self.assertEqual(pair["XM1"], (64.0, 2.0))
        self.assertEqual(pair["XM2"], (64.0, 2.0))
        wide = sr.widened(sr.PAIR, 4.0, inst)
        self.assertEqual(wide["XM1"], (64.0, 0.5))

    def test_the_screened_set_is_the_committed_cell_plus_nine_geometries(self):
        cands = sr.candidates()
        self.assertEqual(list(cands)[:1], ["base"])
        self.assertEqual(cands["base"], {})
        self.assertEqual(len(cands), 10)
        self.assertEqual(set(cands["four-l1"]), set(sr.FOUR))
        self.assertEqual(set(cands["pair-l1_sink-l2"]), set(sr.FOUR))
        # the all-L set is every L = 0.5 um instance: all but the two cascode diodes
        self.assertNotIn("XMBCN", cands["all-l1"])
        self.assertNotIn("XMBCP", cands["all-l1"])
        self.assertEqual(len(cands["all-l1"]), len(sr.all_l05()))

    def test_the_committed_candidate_file_is_the_pair_w4_screen_candidate(self):
        """sim/integrator-noise/candidates/i143-pair-w4.spice is what the 45-corner
        record-i143-pair-w4.json ran on: byte-identical to what this tool derives."""
        f = HERE / "candidates" / "i143-pair-w4.spice"
        self.assertEqual(f.read_text(), sr.candidate_netlist(sr.candidates()["pair-w4"]))

    def test_gate_area_counts_every_device_and_the_four_named(self):
        text = sr.candidate_netlist({})
        total, four = sr.gate_area_um2(text)
        self.assertAlmostEqual(four, 2 * 16 * 0.5 + 2 * 2 * 0.5 * 8, places=9)
        self.assertAlmostEqual(total, 2255.28, delta=0.02)
        t2, f2 = sr.gate_area_um2(sr.candidate_netlist(sr.candidates()["pair-w4"]))
        self.assertAlmostEqual(f2, 2 * 64 * 0.5 + 2 * 2 * 0.5 * 8, places=9)   # only the pair is wider
        self.assertAlmostEqual(t2 - total, 48.0, places=9)       # two pair devices, +24 um2 each


class Parsing(unittest.TestCase):
    PRINT = ("\n".join([
        "@@BLOCK grade_nqci",
        "onoise_total = 1.0e-09",
        "onoise_total.m.xint.xota.xm1.msky130_fd_pr__nfet_01v8.1overf = 3.0e-05",
        "onoise_total.m.xint.xota.xm1.msky130_fd_pr__nfet_01v8.id = 4.0e-06",
        "onoise_total.m.xint.xota.xmn1.msky130_fd_pr__nfet_01v8.1overf = 2.0e-05",
        "onoise_total_r.xint.xota.xcff1.rs1 = 1.0e-08",
        "@@OP", "gm_input_pair_s = 6.3e-04", "v_out_cm_v = 9.0e-01",
        "@@BLOCK grade_vod", "onoise_total = 4.0e-09",
        "onoise_total.m.xint.xota.xm1.msky130_fd_pr__nfet_01v8.1overf = 6.0e-05",
        "@@BLOCK folded_nqci", "onoise_total = 2.0e-08",
        "@@SETTLE", "err_phase = 2.5e-07", "t_1e4 = 7.4e-08",
    ]))

    def test_device_mechanism_leaves_are_squared_and_kept_per_pair(self):
        leaves = sr.parse_device_mechanism(self.PRINT)
        self.assertEqual(set(leaves), {"grade_nqci", "grade_vod", "folded_nqci"})
        self.assertAlmostEqual(leaves["grade_nqci"][("xint.xota.xm1", "1overf")], 9.0e-10)
        self.assertAlmostEqual(leaves["grade_nqci"][("xint.xota.xm1", "id")], 1.6e-11)
        self.assertAlmostEqual(leaves["grade_nqci"][("xint.xota.xmn1", "1overf")], 4.0e-10)

    def test_scalars_are_read_between_their_marker_and_the_next_one(self):
        op = sr.parse_scalars(self.PRINT, "OP", ("gm_input_pair_S", "v_out_cm_V"))
        self.assertEqual(op, {"gm_input_pair_S": 6.3e-04, "v_out_cm_V": 0.9})
        self.assertEqual(sr.parse_scalars(self.PRINT, "BLOCK", ("err_phase",)), {})

    def test_the_settling_print_is_read_by_name(self):
        self.assertEqual(sr._parse_settling(self.PRINT)["err_phase"], 2.5e-07)
        self.assertIsNone(sr._parse_settling(self.PRINT)["t_1e3"])

    def test_groups_name_the_four_devices_and_the_rest(self):
        self.assertEqual(sr.group_of("xint.xota.xm1"), "input_pair")
        self.assertEqual(sr.group_of("xint.xota.xmn2"), "nmos_sinks")
        self.assertEqual(sr.group_of("xint.xota.xmp1"), "ota_other")
        self.assertEqual(sr.group_of("xint.xsti_p"), "cell_switches_and_passives")


def bands(fl_grade=2.8e-9, fl_fold=4.0e-9, th_bb=6.0e-12, th_sub=7.4e-10, th_fold=1.6e-8,
          four_grade=2.7e-9):
    out = {}
    for b in sr.BANDS:
        tag = b[0] + "_nqci"
        flick = {"grade": fl_grade, "folded": fl_fold, "baseband": fl_grade * 1.02,
                 "full": fl_grade + fl_fold + 4e-9}.get(b[0], 4e-9)
        th = {"baseband": th_bb, "subnyquist": th_sub, "folded": th_fold,
              "grade": th_bb * 0.98}.get(b[0], 1e-8)
        out[tag] = {"flicker_V2": flick, "thermal_and_shot_V2": th,
                    "flicker_by_device_V2": {"xint.xota.xm1": four_grade / 4.0,
                                             "xint.xota.xm2": four_grade / 4.0,
                                             "xint.xota.xmn1": four_grade / 4.0,
                                             "xint.xota.xmn2": four_grade / 4.0}}
    return out


class Projection(unittest.TestCase):
    def test_flicker_is_the_grade_band_plus_the_folded_share_over_osr(self):
        p = sr.project(bands(), 2.0)
        self.assertAlmostEqual(p["flicker_grade_V2"], 4.0 * (2.8e-9 + 4.0e-9 / 128))
        self.assertAlmostEqual(p["flicker_grade_band_V2"], 1.12e-8)
        self.assertAlmostEqual(p["flicker_grade_margin_db"],
                               10 * math.log10(1.43e-10 / p["flicker_grade_V2"]))

    def test_thermal_is_baseband_plus_only_the_power_above_nyquist_folded(self):
        p = sr.project(bands(), 2.0)
        self.assertAlmostEqual(p["thermal_inband_V2"], 4.0 * (6.0e-12 + 1.6e-8 / 128))
        self.assertAlmostEqual(p["thermal_inband_archive_V2"], 4.0 * (6.0e-12 + (7.4e-10 + 1.6e-8) / 128))
        self.assertGreater(p["thermal_inband_archive_V2"], p["thermal_inband_V2"])

    def test_the_floor_outside_the_four_devices_uses_per_device_flicker(self):
        p = sr.project(bands(), 2.0)
        self.assertAlmostEqual(p["flicker_outside_four_devices"]["grade_V2"], 4.0 * (2.8e-9 - 2.7e-9))
        # the folded band's floor is flicker-only too: never the device totals
        self.assertAlmostEqual(p["flicker_outside_four_devices"]["folded_V2"], 4.0 * (4.0e-9 - 2.7e-9))

    def test_a_negative_floor_from_rounding_is_clamped_to_zero(self):
        b = bands(four_grade=2.81e-9)
        self.assertEqual(sr.project(b, 2.0)["flicker_outside_four_devices"]["grade_V2"], 0.0)


class ScreenRecord(unittest.TestCase):
    """The committed screen-i143.json: ten geometries, three bias points, one corner."""

    @classmethod
    def setUpClass(cls):
        cls.rec = json.loads((HERE / "screen-i143.json").read_text())

    def test_the_screen_ran_the_whole_set_at_the_anchor_on_the_committed_cell(self):
        self.assertEqual(self.rec["corner_id"], "tt/1.800V/27C")
        self.assertEqual(self.rec["source"], "T")
        self.assertEqual(set(self.rec["candidates"]), set(sr.candidates()))
        for name, biases in self.rec["candidates"].items():
            self.assertEqual(set(biases), set(sr.BIASES), name)
        self.assertEqual(self.rec["committed_ota_netlist_sha256"],
                         sc.sha256(sr.REPO / "design/ota/ota_fd.spice"))

    def test_the_candidate_netlist_hash_is_the_one_that_ran(self):
        import hashlib
        base = self.rec["candidates"]["base"]["standalone_5uA"]
        # `base` is the committed cell with its continuation lines joined
        self.assertEqual(base["ota_netlist_sha256"],
                         hashlib.sha256(sr.candidate_netlist({}).encode()).hexdigest())
        cand = self.rec["candidates"]["pair-w4"]["standalone_5uA"]
        self.assertEqual(cand["ota_netlist_sha256"],
                         sc.sha256(HERE / "candidates" / "i143-pair-w4.spice"))

    def test_every_run_closed_its_in_band_decomposition_and_keeps_both_mechanisms(self):
        for name, biases in self.rec["candidates"].items():
            for bias, run in biases.items():
                est = run["first_stage_estimate"]
                for key in ("flicker_grade_V2", "thermal_inband_V2"):
                    self.assertTrue(math.isfinite(est[key]) and est[key] > 0, f"{name} {bias} {key}")
                for band in ("grade", "baseband", "audio"):
                    self.assertLessEqual(abs(run["bands_nqci_V2"][band]["closure_devices_rel"]),
                                         rn.DEV_CLOSURE_TOL, f"{name} {bias} {band}")
                self.assertAlmostEqual(est["flicker_grade_V2"], est["flicker_grade_band_V2"]
                                       + est["flicker_folded_V2"] / sr.OSR, delta=est["flicker_grade_V2"] * 1e-12)

    def test_what_the_screen_found(self):
        """The numbers the README and the PR quote: no screened geometry comes
        near the 19 dB the flicker line needs, and the thermal line is missed
        by the committed cell at the anchor on the first stage alone."""
        c = self.rec["candidates"]
        base = c["base"]["standalone_5uA"]["first_stage_estimate"]
        self.assertAlmostEqual(base["flicker_grade_margin_db"], -18.95, places=2)
        self.assertLess(base["thermal_inband_margin_db"], 0.0)
        best = max(run["first_stage_estimate"]["flicker_grade_improvement_db"] or 0.0
                   for name in c if name != "base" for run in c[name].values())
        self.assertLess(best, 6.0)
        pair = c["pair-w4"]["standalone_5uA"]["first_stage_estimate"]
        self.assertAlmostEqual(pair["flicker_grade_improvement_db"], 3.4, places=1)
        # the assembled bias is half the standalone one: about 86 uA per OTA
        self.assertAlmostEqual(abs(c["base"]["assembled_2p5uA"]["operating_point"]["i_vdda_a"]) * 1e6,
                               86.2, delta=0.2)
        # the committed cell's own step does not settle at the assembled bias
        self.assertGreater(c["base"]["assembled_2p5uA"]["settling"]["err_phase"], 1e-2)
        # the floor outside the four named devices is the PMOS top sources' share
        self.assertGreater(base["flicker_outside_four_devices"]["grade_V2"], 4.0e-10)
        self.assertLess(base["flicker_outside_four_devices"]["grade_V2"], 5.0e-10)

if __name__ == "__main__":
    unittest.main()
