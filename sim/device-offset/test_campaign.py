import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import prepare
import run_campaign as campaign


def bracket(name, lo):
    return {"name": name, "status": "pass",
            "search": {"converged": True, "lo": lo, "hi": lo + 2e-6}}


class OffsetTests(unittest.TestCase):
    def setUp(self):
        self.request = prepare.make_request("ota", "probe", "a" * 64)
        self.request["monte_carlo"]["n"] = 2
        self.rows = [{
            "status": "pass", "corner_id": "tt_mm/1.800V/27C/mc" + str(i),
            "process": "tt_mm", "supply_v": {"vdda": 1.8}, "temperature_c": 27,
            "monte_carlo": {"sample_index": i, "seed_scope": "point", "mismatch_seed": 100 + i},
            "measurements": [bracket("null_v", offset - 1e-6)],
        } for i, offset in enumerate([0.008, -0.002])]

    def test_signed_statistics_and_fs(self):
        result = campaign.distributions("ota", self.request, self.rows[::-1])
        tt = result[campaign.anchor_name(campaign.TT)]
        self.assertAlmostEqual(tt["mean_V"], -0.003)
        self.assertAlmostEqual(tt["mean_se_V"], 0.005)
        self.assertAlmostEqual(tt["sigma_V"], 0.005 * 2 ** 0.5)
        self.assertAlmostEqual(tt["sigma_se_V"], 0.005)
        self.assertAlmostEqual(tt["max_offset_half_bracket_V"], 1e-6)
        self.assertAlmostEqual(campaign.model_mapping("ota", result)[campaign.anchor_name(campaign.TT)]
                               ["mean_FS"], -0.0025)

    def test_unresolved_aperture_in_resolution(self):
        c = {"measurements": [bracket("neg_edge", 0.001), bracket("pos_edge", 0.001008)]}
        offset, half_width = campaign.offset_interval(c, "comparator")
        self.assertAlmostEqual(offset, -0.001005)
        self.assertAlmostEqual(half_width, 5e-6)

    def test_failed_missing_unbracketed_cannot_be_dropped(self):
        rows = [dict(self.rows[1], status="error", diagnostics=[{"message": "[search_bracket_invalid]"}])]
        with self.assertRaisesRegex(ValueError, r"failed 1 \[0\], unbracketed 1 \[1\]"):
            campaign.distributions("ota", self.request, rows)

    def test_duplicate_or_unconverged_sample(self):
        with self.assertRaisesRegex(ValueError, "unexpected sample"):
            campaign.distributions("ota", self.request, self.rows[:1] * 2)
        rows = copy.deepcopy(self.rows)
        rows[0]["measurements"][0]["search"]["converged"] = False
        with self.assertRaisesRegex(ValueError, r"failed 1 \[0\]"):
            campaign.distributions("ota", self.request, rows)

    def test_repeated_seed_does_not_establish_zero_spread(self):
        self.rows[1]["monte_carlo"]["mismatch_seed"] = self.rows[0]["monte_carlo"]["mismatch_seed"]
        with self.assertRaisesRegex(ValueError, "sample identity mismatch"):
            campaign.distributions("ota", self.request, self.rows)

    def test_comparator_lists_unverified_and_unreported_families(self):
        request = prepare.make_request("comparator", "pilot", "a" * 64, [campaign.TT])
        request["monte_carlo"]["n"] = len(self.rows)
        for row in self.rows:
            edge = row["measurements"][0]
            row["measurements"] = [dict(edge, name=name) for name in ("neg_edge", "pos_edge")]
        families = [{"family": "mosfet", "active": True}, {"family": "capacitor", "active": None}]
        env = {"netlist_sha256": "deck", "engine_version": "47",
               "monte_carlo": dict(request["monte_carlo"], family_mismatch=families)}
        report = {"environment": env, "provenance": {"klt_version": "0.10.14"},
                  "corners": self.rows, "status": "pass"}
        with patch.object(campaign, "fleet_receipts", return_value=[]):
            record = campaign.reduce_run("comparator", "pilot", report, request, {}, "deck")
        self.assertCountEqual(record["not_covered"], ["capacitor", "resistor"])

    def test_prepared_inputs(self):
        for dut in prepare.DUT:
            self.assertIn("sky130_fd_pr__", prepare.circuit(dut))
            pilot = prepare.make_request(dut, "pilot", "a" * 64)
            self.assertEqual(len(pilot["corners"]["units"]), 7)
            points = [campaign.TT, *prepare.ANCHOR_POINTS[-2:]]
            full = prepare.make_request(dut, "all", "a" * 64, points)
            control = prepare.make_request(dut, "off", "a" * 64, points)
            self.assertNotEqual(pilot["monte_carlo"]["seed"], full["monte_carlo"]["seed"])
            self.assertGreaterEqual(full["monte_carlo"]["n"], 200)
            for key in full.keys() - {"monte_carlo"}:
                self.assertEqual(full[key], control[key])
            self.assertEqual(full["backend"], "batch")
            self.assertEqual(control["monte_carlo"]["mismatch_scale"], 0)
            self.assertEqual(full["monte_carlo"]["seed"], control["monte_carlo"]["seed"])

    def test_production_uses_each_devices_own_two_worst_pilot_anchors(self):
        # Opposite pilot rankings expose accidentally sharing an OTA selection
        # with the comparator, selecting TT twice, or sorting sigma as text.
        calls = []
        def stub_run(directory, inputs, dut, mode, points=None):
            calls.append((dut, mode, points))
            points = points or prepare.ANCHOR_POINTS
            result = {}
            for i, point in enumerate(points):
                sigma = (i + 1 if dut == "ota" else 7 - i) * 1e-3
                result[campaign.anchor_name(point)] = {
                    "sigma_V": sigma, "mean_V": 0, "mean_se_V": 0, "sigma_se_V": 0,
                }
            return {"populations": result}

        with tempfile.TemporaryDirectory() as temp, patch.object(campaign, "run", stub_run):
            directory = Path(temp)
            (directory / "inputs.json").write_text(json.dumps({
                "source_sha256": {}, "pdk_sources": "fixture", "pdk_stamp_sha256": "a" * 64,
                "models_lib_sha256": "b" * 64,
            }))
            for dut in prepare.DUT:
                (directory / f"{dut}.cir").write_text(prepare.circuit(dut))
            record = campaign.campaign(directory)
        for dut, indices in (("comparator", [0, 1, 2]), ("ota", [0, 6, 5])):
            selected = [prepare.ANCHOR_POINTS[i] for i in indices]
            self.assertIn((dut, "all", selected), calls)
            self.assertIn((dut, "off", selected), calls)
            param = "ci_offset" if dut == "ota" else "comparator_offset"
            self.assertEqual(list(record["model_b"][param]["by_anchor"]),
                             [campaign.anchor_name(p) for p in selected])

    def test_local_and_unpinned_batch_receipts_rejected(self):
        inputs = {"models_lib_sha256": "a" * 64, "pdk_stamp_sha256": "b" * 64}
        with self.assertRaisesRegex(ValueError, "batch worker"):
            campaign.fleet_receipts({"backend": {"resolved": "local"}}, inputs)
        worker = {"pdk_stamp_comparison": {"status": "match"},
                  "pdk": {"stamp_sha256": inputs["pdk_stamp_sha256"]}}
        job = {"provider": "aws-batch-fleet", "job_id": "example", "runner_klt_version": "0.10.14",
               "runner_models_lib_sha256": inputs["models_lib_sha256"], "worker_environment": worker}
        env = {"backend": {"resolved": "batch"}, "engine_host": "worker", "remote": {"fleet": [job]},
               "models_lib_sha256": inputs["models_lib_sha256"]}
        self.assertEqual(campaign.fleet_receipts(env, inputs)[0]["job_id"], "example")
        worker["pdk_stamp_comparison"]["status"] = "not_comparable"
        with self.assertRaisesRegex(ValueError, "worker PDK"):
            campaign.fleet_receipts(env, inputs)


if __name__ == "__main__":
    unittest.main()
