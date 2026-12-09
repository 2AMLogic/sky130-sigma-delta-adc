"""Tests for the decimator power bench's generated vectors. Run:
python3 -I -m unittest discover -s layout/digital/power -p 'test_make_vectors.py'

No simulator, no klt: the module under test is the pure render. What is
pinned:

- the committed decimator_power_vectors.v is what the committed sample files
  and the bit-exact model render today (a moved sample or model goes red);
- the stream is stored with clock 0 at bit 0: the bench reads `stream[n]`, and
  a literal written in record order would feed the filter a time-reversed
  stream (its own word check caught exactly that);
- the seven anchors are the DR-002 anchor set, and each anchor's expected
  words are the model's for its own stream.
"""
import pathlib
import re
import sys
import unittest

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parents[2]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(REPO / "sim"))

import make_vectors as mv  # noqa: E402
from settling_common import ANCHOR_POINTS  # noqa: E402


class Vectors(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.anchors = mv.anchors()
        cls.text = mv.OUTPUT.read_text()
        cls.literals = re.findall(r"bits\[(\d+)\] = 4096'b([01]+);", cls.text)
        cls.words = {}
        for index, sign, value in re.findall(r"word\[(\d+)\] = ([+-])16'sd(\d+);", cls.text):
            cls.words[int(index)] = int(sign + value)

    def test_the_committed_module_is_what_the_sources_render(self):
        self.assertEqual(mv.render(self.anchors), self.text)

    def test_the_anchors_are_the_dr002_anchor_set(self):
        self.assertEqual(sorted(entry["point"] for entry in self.anchors),
                         sorted((p, t, v) for p, v, t in ANCHOR_POINTS))
        self.assertEqual(len(self.anchors), 7)

    def test_clock_zero_is_bit_zero_of_each_literal(self):
        self.assertEqual(len(self.literals), 7)
        for index, literal in self.literals:
            entry = self.anchors[int(index)]
            self.assertEqual(len(literal), mv.N_CLOCKS)
            self.assertEqual(literal[::-1], "".join(map(str, entry["bits"])))

    def test_each_anchor_s_words_are_the_model_s_for_its_own_stream(self):
        for a, entry in enumerate(self.anchors):
            got = [self.words[a * mv.N_WORDS + k] for k in range(mv.N_WORDS)]
            self.assertEqual(got, entry["words"], entry["id"])
            self.assertEqual(len(got), 64)

    def test_the_stream_is_the_sample_file_s_comparator_output(self):
        import json
        for entry in self.anchors:
            sample = json.loads((REPO / entry["samples"]).read_text())
            self.assertEqual([1 if y > 0 else 0 for y in sample["y"]], entry["bits"])
            self.assertEqual(sample["n_clocks"], mv.N_CLOCKS)
            process, temperature, vdda = entry["point"]
            self.assertEqual((process, vdda, temperature),
                             (sample["process"], sample["vdda_v"], sample["temperature_c"]))
            self.assertEqual(entry["point_id"], f"{process}/{temperature}C/{vdda:.2f}V")

    def test_the_header_states_the_shape(self):
        for line in ("parameter integer N_ANCHORS = 7;", "parameter integer N_CLOCKS = 4096;",
                     "parameter integer N_WORDS = 64;", "`timescale 1ps/1ps"):
            self.assertIn(line, self.text)


if __name__ == "__main__":
    unittest.main()
