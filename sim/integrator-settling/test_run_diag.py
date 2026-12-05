"""Tests for the two issue #92 probe runners' shared deck run. Run:
python3 -I -m unittest discover -s sim/integrator-settling -p 'test_*.py'

No ngspice, no PDK, no git: `subprocess.run` is patched to hand back a canned
ngspice log, and `fill_deck` fills the committed diag_1v62.cir.tmpl with a
fake PDK library path. What is pinned is run_deck's own contract (issue #417)
-- the one definition `run_diag.run` and `run_variants.run` now share: the
files it writes, the command it runs, the scalars it returns for a plain
`print` name and an `m_`-prefixed `.meas` result alike, and the REFUSE exit
when ngspice fails or a figure of merit is missing -- plus what each runner
keeps of the result.
"""
import contextlib
import io
import pathlib
import subprocess
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

HERE = pathlib.Path(__file__).resolve().parent
# `sim/` is not on sys.path under `python3 -I`: isolated mode drops CWD and
# PYTHONPATH, and `discover -s sim/integrator-settling` puts only the bench
# directory there. Both runners insert it themselves, too late for `import
# run_diag` below.
sys.path.insert(0, str(HERE.parent))

import run_diag                                                         # noqa: E402
import run_variants                                                     # noqa: E402

# The port order klt netlist declared before issue #92 regrouped it; any
# order with the expected port set fills the deck.
NETLIST = (b".subckt integrator voutp voutn vinp vinn vrefp vrefn vcm ibias "
           b"phi1 phi1b phi1e phi2 dp dn vdda vssa\n"
           b"X1 voutp vinn sky130_fd_pr__nfet_01v8_lvt\n"
           b"X2 voutn vinp sky130_fd_pr__pfet_01v8_lvt\n"
           + b"".join(f"X{cap}_{side} a b sky130_fd_pr__cap_mim_m3_1 W={dim} L={dim}\n".encode()
                      for cap, dim in (("Csi", 22.17), ("Csr", 22.17), ("Ci", 31.43))
                      for side in ("p", "n")) + b".ends\n")

FOM = {"vod_pre": "5.000000e-01", "vod_end": "1.400000e+00", "step_dv": "9.000000e-01",
       "vod_phase": "1.399987e+00", "err_phase": "1.428571e-05",
       "step_err_vs_ideal": "0.000000e+00", "end_ripple_rel": "-2.000000e-06"}
FOM_NAMES = tuple(FOM)
MEAS = "m_vth_sti_edge = 4.500000e-01"


def log(**drop):
    """A canned ngspice log: the seven figures of merit `fom_lines()` prints
    (any named in `drop` left out) plus one `.meas` result."""
    text = "\n".join(f"{k} = {v}" for k, v in FOM.items() if k not in drop)
    return "Circuit: deck\n" + text + "\n" + MEAS + "\n"


class RunDeck(unittest.TestCase):

    def setUp(self):
        self.tmp = pathlib.Path(tempfile.mkdtemp(prefix="test-run-deck-"))
        self.ng = self.tmp / "ngspice"
        self.pdk_lib = self.tmp / "sky130.lib.spice"

    def run_deck(self, log_text, returncode=0, netlist=NETLIST, stderr=""):
        with mock.patch.object(subprocess, "run",
                               return_value=SimpleNamespace(returncode=returncode,
                                                            stdout=log_text, stderr=stderr)) as run:
            vals = run_diag.run_deck("k", netlist, "fs", -40, 1.62, "0.1p", "PROBE-BLOCK",
                                     self.pdk_lib, self.ng, self.tmp)
        return vals, run

    def test_writes_the_netlist_and_deck_then_runs_ngspice_batch_on_the_deck(self):
        vals, run = self.run_deck(log())

        self.assertEqual((self.tmp / "integrator-k.spice").read_bytes(), NETLIST)
        run.assert_called_once_with(["ngspice", "-b", str(self.tmp / "deck-k.cir")],
                                    capture_output=True, text=True, cwd=self.ng)

    def test_the_deck_is_fill_deck_of_the_same_arguments(self):
        _, _ = self.run_deck(log())

        deck = (self.tmp / "deck-k.cir").read_text()
        self.assertIn(f'.lib "{self.pdk_lib}" fs', deck)
        self.assertIn(".temp -40", deck)
        self.assertIn("Vdda vdda 0 1.62", deck)
        self.assertIn("Clp voutp 0 0.1p", deck)
        self.assertIn("PROBE-BLOCK", deck)
        self.assertIn(f'.include "{self.tmp / "integrator-k.spice"}"', deck)
        self.assertIn("Xint voutp voutn vinp vinn vrefp vrefn vcm ibias "
                      "phi1 phi1b phi1e phi2 dp dn vdda 0 integrator", deck)

    def test_returns_the_figures_of_merit_as_floats(self):
        vals, _ = self.run_deck(log())

        self.assertEqual(vals, {**{k: float(v) for k, v in FOM.items()},
                                "vth_sti_edge": 0.45})

    def test_a_meas_result_is_keyed_without_its_m_prefix(self):
        vals, _ = self.run_deck(log())

        self.assertIn("vth_sti_edge", vals)
        self.assertNotIn("m_vth_sti_edge", vals)

    def test_a_missing_figure_of_merit_refuses_with_the_log_tail(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err), self.assertRaises(SystemExit) as raised:
            self.run_deck(log(end_ripple_rel=""))

        self.assertEqual(str(raised.exception),
                         "REFUSE: ngspice did not produce the scalars for 'k'")
        self.assertIn(MEAS, err.getvalue())

    def test_a_failed_ngspice_refuses_even_with_every_scalar_present(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err), self.assertRaises(SystemExit) as raised:
            self.run_deck(log(), returncode=1)

        self.assertEqual(str(raised.exception),
                         "REFUSE: ngspice did not produce the scalars for 'k'")

    def test_a_netlist_without_the_integrator_subckt_refuses_before_ngspice_runs(self):
        with mock.patch.object(subprocess, "run") as run, self.assertRaises(SystemExit) as raised:
            run_diag.run_deck("k", b"* no subckt here\n", "fs", -40, 1.62, "0.1p",
                              "PROBE-BLOCK", self.pdk_lib, self.ng, self.tmp)

        run.assert_not_called()
        self.assertEqual(str(raised.exception),
                         "REFUSE: no '.subckt integrator' line in the netlist")


class RunnersOverRunDeck(unittest.TestCase):
    """What each runner keeps of run_deck's result."""

    def setUp(self):
        self.tmp = pathlib.Path(tempfile.mkdtemp(prefix="test-run-deck-"))
        self.ng, self.pdk_lib = self.tmp / "ngspice", self.tmp / "sky130.lib.spice"

    def patch_run(self, log_text):
        return mock.patch.object(subprocess, "run", return_value=SimpleNamespace(
            returncode=0, stdout=log_text, stderr=""))

    def test_run_variants_keeps_only_the_figures_of_merit_and_the_minimal_probes(self):
        with self.patch_run(log()):
            vals = run_variants.run("k", NETLIST, "fs", -40, 1.62, self.ng, self.pdk_lib, self.tmp)

        self.assertEqual(tuple(vals), FOM_NAMES)
        self.assertNotIn("vth_sti_edge", vals)
        deck = (self.tmp / "deck-k.cir").read_text()
        self.assertIn("save v(vod) v(voutp) v(voutn)", deck)
        self.assertIn("abs(abs(step_dv) - 0.9)/0.9", deck)
        self.assertIn("meas tran vod_phase", deck)
        self.assertNotIn("[id]", deck, "the device probes stay with run_diag")

    def test_run_diag_stamps_the_switch_models_and_every_scalar(self):
        with self.patch_run(log()):
            res = run_diag.run("k", NETLIST, "fs", -40, 1.62, "0.1p", self.ng, self.pdk_lib, self.tmp)

        self.assertEqual(res["netlist_sha256"], run_diag.sha256_bytes(NETLIST))
        self.assertEqual(res["switch_nmos_model"], "sky130_fd_pr__nfet_01v8_lvt")
        self.assertEqual(res["switch_pmos_half"], "sky130_fd_pr__pfet_01v8_lvt")
        self.assertEqual(res["values"]["vth_sti_edge"], 0.45)
        self.assertEqual(res["values"]["err_phase"], float(FOM["err_phase"]))
        self.assertIn("[id]", (self.tmp / "deck-k.cir").read_text())

    def test_rescaled_cell_has_its_own_step_in_both_probe_decks(self):
        cell = NETLIST.replace(b"31.43", b"40.64")
        with self.patch_run(log()):
            res = run_diag.run("diag", cell, "tt", 27, 1.8, "0.1p", self.ng, self.pdk_lib, self.tmp)
            run_variants.run("var", cell, "tt", 27, 1.8, self.ng, self.pdk_lib, self.tmp)
        self.assertEqual(res["ideal_step_diff_V"], 0.54)
        for tag in ("diag", "var"):
            self.assertIn("abs(abs(step_dv) - 0.54)/0.54", (self.tmp / f"deck-{tag}.cir").read_text())

    def test_run_diag_reads_a_netlist_with_plain_nfet_and_no_pmos_half(self):
        plain = NETLIST.replace(b"nfet_01v8_lvt", b"nfet_01v8").replace(b"pfet_01v8_lvt", b"pfet_01v8")
        with self.patch_run(log()):
            res = run_diag.run("k", plain, "fs", -40, 1.62, "0.1p", self.ng, self.pdk_lib, self.tmp)

        self.assertEqual(res["switch_nmos_model"], "sky130_fd_pr__nfet_01v8")
        self.assertIsNone(res["switch_pmos_half"])


if __name__ == "__main__":
    unittest.main()
