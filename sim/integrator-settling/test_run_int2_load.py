"""No simulation: committed inputs, the load's premise and the wiring figure."""
import pathlib, re, sys, tempfile, unittest

HERE = pathlib.Path(__file__).resolve().parent
BENCH = HERE.parent / "int2-load"
sys.path.insert(0, str(BENCH))
import run_int2_load as r


def farads(text):
    return float(text.rstrip("p")) * 1e-12


class Int2Load(unittest.TestCase):
    def test_committed_inputs_match_generator(self):
        with tempfile.TemporaryDirectory() as tmp:
            r.write_inputs(pathlib.Path(tmp))
            for v in r.VARIANTS:
                for name in (r.deck_name(v), f"request_{v}.json"):
                    self.assertEqual((pathlib.Path(tmp) / name).read_text(),
                                     (BENCH / name).read_text(), name)

    def test_o2_drives_only_the_comparator(self):
        text = (r.REPO / "design/modulator/modulator.spice").read_text()
        body = text.split(".subckt modulator ")[1].split(".ends")[0]
        users = {line.split()[0] for line in body.splitlines()
                 if re.search(r"\bo2[pn]\b", line)}
        self.assertEqual(users, {"xi2", "xcmp"})

    def test_wiring_caps_cover_the_extraction(self):
        extracted = r.extracted_wiring_cap()
        self.assertEqual(len(extracted), 2)
        for c in extracted.values():
            self.assertGreater(c, 0)
            self.assertLessEqual(c, farads(r.WIRING["int2driven"]))
            self.assertLessEqual(2 * c, farads(r.WIRING["int2margin"]))


if __name__ == "__main__":
    unittest.main()
