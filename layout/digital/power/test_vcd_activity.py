"""Tests for the power bench's trace reduction and its bench-log reader. Run:
python3 -I -m unittest discover -s layout/digital/power -p 'test_vcd_activity.py'

No simulator: the traces are written here. What is pinned:

- a toggle is counted between two known values only, per bit for a vector, and
  wherever it falls in the half-open window; a change on the window's last
  timestamp is outside it;
- high time is integrated per bit, from the state the window opens in;
- an x or z bit gives no toggle and no high time, and is counted as an unknown
  event rather than silently skipped;
- the clock count is the rising edges inside the window, not an assumption;
- several windows share one trace and the state carries across the gap.
"""
import pathlib
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import run_power as rp  # noqa: E402
import vcd_activity as va  # noqa: E402

HEADER = """$date
	today
$end
$timescale
	1ps
$end
$scope module power_tb $end
$scope module dut $end
$var wire 1 ! clk $end
$var wire 1 " a $end
$var wire 2 # b [1:0] $end
$var wire 1 $ c $end
$upscope $end
$upscope $end
$enddefinitions $end
#0
$dumpvars
0!
0"
b00 #
x$
$end
"""

BODY = """#10
1!
1"
#20
0!
#30
1!
b01 #
1$
#40
0!
0"
#50
1!
1"
"""


class ReduceTrace(unittest.TestCase):
    def write(self, text):
        f = tempfile.NamedTemporaryFile("w", suffix=".vcd", delete=False)
        f.write(text)
        f.close()
        self.addCleanup(lambda: pathlib.Path(f.name).unlink())
        return pathlib.Path(f.name)

    def reduce(self, body, windows):
        return va.reduce_trace(self.write(HEADER + body), windows)

    def test_toggles_duty_and_clocks_of_one_window(self):
        trace = self.reduce(BODY, [(10, 50)])
        window = trace["windows"][0]
        names = [name for _, name, _ in trace["variables"]]
        self.assertEqual(names, ["clk", "a", "b", "c"])
        self.assertEqual([width for _, _, width in trace["variables"]], [1, 1, 2, 1])
        by = dict(zip(names, window["toggles"]))
        self.assertEqual(by, {"clk": 4, "a": 2, "b": 1, "c": 0})
        self.assertEqual(window["unknown"], [0, 0, 0, 1])
        self.assertEqual(window["clocks"], 2)
        m = va.moments(trace["variables"], window)
        self.assertEqual(m["bits"], 5)
        self.assertEqual(m["toggles"], 7)
        self.assertEqual(m["activity"], 7 / 10)
        self.assertAlmostEqual(m["duty"], (0.5 + 0.75 + 0.25 * 2 + 0.5) / 5)
        self.assertEqual(m["never_toggling_bits"], 1)
        self.assertEqual(m["unknown_events"], 1)
        self.assertEqual(m["activity_histogram_bits"], {">1.9": 1, "1.0": 1, "0.2": 2, "0": 1})

    def test_high_time_is_per_bit_of_a_vector(self):
        trace = self.reduce(BODY, [(10, 50)])
        high = dict(zip((n for _, n, _ in trace["variables"]), trace["windows"][0]["high"]))
        self.assertEqual(high["clk"], 20)
        self.assertEqual(high["a"], 30)
        self.assertEqual(high["b"], 20)
        self.assertEqual(high["c"], 20)

    def test_a_change_on_the_last_timestamp_is_outside(self):
        trace = self.reduce(BODY + "#60\n0!\n0\"\n", [(10, 50), (50, 60)])
        first, second = trace["windows"]
        self.assertEqual(first["clocks"], 2)
        self.assertEqual(second["clocks"], 1)
        self.assertEqual(dict(zip((n for _, n, _ in trace["variables"]), second["toggles"])),
                         {"clk": 1, "a": 1, "b": 0, "c": 0})

    def test_state_carries_across_the_gap_between_windows(self):
        trace = self.reduce(BODY, [(20, 30), (40, 50)])
        high = dict(zip((n for _, n, _ in trace["variables"]), trace["windows"][1]["high"]))
        self.assertEqual(high["a"], 0)
        self.assertEqual(high["b"], 10)
        self.assertEqual(high["clk"], 0)

    def test_a_trace_that_ends_inside_a_window_is_refused(self):
        with self.assertRaises(ValueError):
            self.reduce(BODY, [(10, 70)])

    def test_windows_the_trace_never_reaches_are_refused(self):
        with self.assertRaises(ValueError):
            self.reduce(BODY, [(60, 70)])

    def test_an_unknown_bit_never_toggles(self):
        body = BODY.replace("1$\n", "z$\n", 1).replace("#40\n0!\n0\"\n", "#40\n0!\n0\"\n0$\n")
        trace = self.reduce(body, [(10, 50)])
        window = trace["windows"][0]
        self.assertEqual(window["toggles"][3], 0)
        self.assertEqual(window["unknown"][3], 2)
        m = va.moments(trace["variables"], window)
        self.assertEqual(m["unknown_events"], 2)
        self.assertEqual(m["duty"], (0.5 + 0.75 + 0.25 * 2) / 5)

    def test_a_missing_clock_is_refused(self):
        with self.assertRaises(ValueError):
            va.reduce_trace(self.write(HEADER.replace("clk", "kcl") + BODY), [(10, 50)])

    def test_a_vector_with_an_x_digit_is_unknown_not_a_toggle(self):
        body = BODY.replace("b01 #\n", "bx1 #\n")
        trace = self.reduce(body, [(10, 50)])
        window = trace["windows"][0]
        self.assertEqual(window["toggles"][2], 0)
        self.assertEqual(window["unknown"][2], 1)


class Coverage(unittest.TestCase):
    def test_a_vector_covers_its_bits_and_a_scalar_itself(self):
        variables = [("a", "acc", 3), ("b", "sr[4]", 2), ("c", "clk", 1)]
        design = ["acc[0]", "acc[1]", "acc[2]", "sr[4][0]", "sr[4][1]", "clk", "prod[33]"]
        self.assertEqual(va.untraced_nets(design, variables), ["prod[33]"])

    def test_an_escaped_verilog_name_is_the_plain_name(self):
        variables, scopes = va.read_header(HEADER.replace("$var wire 1 \" a $end",
                                                          "$var wire 1 \" \\a\\[0\\] $end").splitlines(True))
        self.assertEqual([name for _, name, _ in variables], ["clk", "a[0]", "b", "c"])

    def test_the_def_s_nets_section(self):
        text = "COMPONENTS 1 ;\nEND COMPONENTS\nPINS 1 ;\nEND PINS\nNETS 3 ;\n- a ( X Y ) + ROUTED\n" \
               "  ;\n- \\dout\\[0\\] ( X ) + ROUTED\n  ;\n- rnd[18] + USE SIGNAL ;\nEND NETS\n" \
               "SPECIALNETS 2 ;\n- VDDD + PORT VDDD + SPECIAL\nEND SPECIALNETS\n"
        self.assertEqual(rp.def_nets(text), ["a", "dout[0]", "rnd[18]"])


class BenchLog(unittest.TestCase):
    def test_every_anchor_line_is_merged_into_one_row(self):
        log = ("POWER_BENCH anchor=0 window_start=100\n"
               "POWER_BENCH anchor=0 window_end=900\n"
               "POWER_BENCH anchor=0 clocks=4096 strobes=64 mismatches=0 xwords=0\n"
               "VCD info: dumpfile power.vcd opened for output.\n"
               "POWER_BENCH anchor=1 window_start=1000\n"
               "POWER_BENCH anchor=1 window_end=1800\n"
               "POWER_BENCH anchor=1 clocks=4096 strobes=63 mismatches=1 xwords=0\n")
        self.assertEqual(rp.bench_log(log), [
            {"window_start": 100, "window_end": 900, "clocks": 4096, "strobes": 64,
             "mismatches": 0, "xwords": 0},
            {"window_start": 1000, "window_end": 1800, "clocks": 4096, "strobes": 63,
             "mismatches": 1, "xwords": 0}])


if __name__ == "__main__":
    unittest.main()
