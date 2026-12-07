"""Tests for lib/land.py: outer_len (two-pad and one-row footprints) and the `python3 -m lib.land` CLI
(docs/spec/labels.md "Land rows and the [land] map")."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
from lib import land  # noqa: E402
from tests.test_label import data, part_dir, pad, row  # noqa: E402

CHIP_MAP = {"pad_gap": "gap", "outer_len": "outer", "pad_l": "l"}
CHIP_ROWS = row("gap", typ=0.7) + row("outer", typ=2.5) + row("l", typ=1.25)


def chip2():
    """Two pads 1.6 mm centre to centre, 0.9 x 1.25 mm, one row: pad_gap 0.7, outer_len 2.5."""
    return '(footprint "C"\n' + pad(1, -0.8, 0, 0.9, 1.25) + "\n" + pad(2, 0.8, 0, 0.9, 1.25) + "\n)\n"


def row3():
    """Three pads on one row, 1.6 mm pitch: outer_len 4.1, pad_w not printed anywhere."""
    return '(footprint "R"\n' + "\n".join(pad(i + 1, -1.6 + 1.6 * i, 0, 0.9, 1.25) for i in range(3)) + "\n)\n"


class TestOuterLen(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def measure(self, text):
        f = self.root / "f.kicad_mod"
        f.write_text(text)
        return land.measure(f)

    def test_outer_len_two_pads(self):
        dims, problems = self.measure(chip2())
        self.assertEqual(problems, [])
        self.assertEqual((dims["outer_len"], dims["pad_gap"], dims["pad_w"]), (2.5, 0.7, 0.9))
        self.assertNotIn("row_span", dims)

    def test_outer_len_not_on_two_rows(self):
        dims, _ = self.measure(
            '(footprint "S"\n' + "\n".join(pad(i + 1, round((i - 1.5) * 1.27, 4), 2.7 if i < 2 else -2.7, 0.6, 1.55)
                                           for i in range(4)) + "\n)\n")
        self.assertIn("row_span", dims)
        self.assertNotIn("outer_len", dims)


class TestOuterLenCheck(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def state(self, fp, rows):
        d = part_dir(self.root, fp, land_map=CHIP_MAP, rows=rows)
        return land.check(d, data(d))

    def test_two_pads_verified_without_pad_w(self):
        self.assertEqual(self.state(chip2(), CHIP_ROWS), (land.VERIFIED, []))

    def test_three_pads_still_need_pad_w(self):
        st, why = self.state(row3(), CHIP_ROWS)
        self.assertEqual(st, land.UNCHECKED)
        self.assertIn("incomplete: pad_w", why[0])

    def test_two_pads_pad_gap_only_needs_pad_w(self):
        d = part_dir(self.root, chip2(), land_map={"pad_gap": "gap", "pad_l": "l"}, rows=CHIP_ROWS)
        st, why = land.check(d, data(d))
        self.assertEqual(st, land.UNCHECKED)
        self.assertIn("incomplete: pad_w", why[0])

    def test_two_pads_outer_len_only_needs_pad_w(self):
        d = part_dir(self.root, chip2(), land_map={"outer_len": "outer", "pad_l": "l"}, rows=CHIP_ROWS)
        st, why = land.check(d, data(d))
        self.assertEqual(st, land.UNCHECKED)
        self.assertIn("incomplete: pad_w", why[0])

    def test_two_pads_in_two_rows_need_pad_w(self):
        two_rows = ('(footprint "C"\n' + pad(1, 0, -1.0, 0.9, 1.25) + "\n" + pad(2, 0, 1.0, 0.9, 1.25) + "\n)\n")
        st, why = self.state(two_rows, CHIP_ROWS)
        self.assertEqual(st, land.UNCHECKED)
        self.assertIn("incomplete: pad_w", why[0])


WSK_PADS = ((1, -2.9845, -0.635, 2.286, 2.032), (2, -3.2766, 1.27, 1.7018, 0.762),
            (3, 3.2766, -1.27, 1.7018, 0.762), (4, 2.9845, 0.635, 2.286, 2.032))
KELVIN_MAP = {"pad_count": "n", "force_len": "a", "force_gap": "l", "sense_len": "e", "sense_wid": "c", "fs_gap": "d",
              "end_span": "b"}
KELVIN_ROWS = (row("n", unit="-", typ=4) + row("a", typ=2.29) + row("l", typ=3.68) + row("e", typ=1.70)
               + row("c", typ=0.76) + row("d", typ=0.51) + row("b", typ=3.30))


def wsk(sense_shift=0.0):
    """The Vishay WSK2512 pad set; sense_shift moves pad 2 toward the centre (mm)."""
    ps = [(n, x + (sense_shift if n == 2 else 0), y, w, h) for n, x, y, w, h in WSK_PADS]
    return '(footprint "W"\n' + "\n".join(pad(*p) for p in ps) + "\n)\n"


class TestKelvin(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def measure(self, text):
        f = self.root / "f.kicad_mod"
        f.write_text(text)
        return land.measure(f)

    def state(self, fp, rows=KELVIN_ROWS):
        d = part_dir(self.root, fp, land_map=KELVIN_MAP, rows=rows)
        return land.check(d, data(d))

    def test_measures_wsk2512(self):
        dims, problems = self.measure(wsk())
        self.assertEqual(problems, [])
        got = {q: round(dims[q], 4) for q in ("force_len", "force_gap", "sense_len", "sense_wid", "fs_gap", "end_span")}
        self.assertEqual(got, {"force_len": 2.286, "force_gap": 3.683, "sense_len": 1.7018, "sense_wid": 0.762,
                               "fs_gap": 0.508, "end_span": 3.302})
        self.assertEqual(dims["pad_count"], 4)
        self.assertNotIn("pitch", dims)

    def test_verified(self):
        self.assertEqual(self.state(wsk()), (land.VERIFIED, []))

    def test_sense_pad_not_flush(self):
        st, why = self.state(wsk(0.3))
        self.assertEqual(st, land.UNCHECKED)
        self.assertIn("kelvin: sense pad not flush with force pad outer edge", why[0])

    def test_row_off_is_diff(self):
        st, why = self.state(wsk(), KELVIN_ROWS.replace("typ = 3.68", "typ = 3.88"))
        self.assertEqual(st, land.DIFF)
        self.assertIn("force_gap (l)", why[0])

    def test_v1_only_quantity_is_a_map_error(self):
        d = part_dir(self.root, wsk(), land_map={**KELVIN_MAP, "pitch": "l"}, rows=KELVIN_ROWS)
        st, why = land.check(d, data(d))
        self.assertEqual(st, land.UNCHECKED)
        self.assertIn("map error", why[0])
        self.assertIn("pitch = l", why[0])

    def test_rotated_90_measures_the_same(self):
        rot = '(footprint "W"\n' + "\n".join(pad(n, y, x, h, w) for n, x, y, w, h in WSK_PADS) + "\n)\n"
        dims, problems = self.measure(rot)
        self.assertEqual(problems, [])
        self.assertEqual({q: round(dims[q], 4) for q in KELVIN_MAP if q != "pad_count"},
                         {"force_len": 2.286, "force_gap": 3.683, "sense_len": 1.7018, "sense_wid": 0.762,
                          "fs_gap": 0.508, "end_span": 3.302})

    def test_missing_quantity_reported(self):
        d = part_dir(self.root, wsk(), land_map={q: k for q, k in KELVIN_MAP.items() if q != "fs_gap"}, rows=KELVIN_ROWS)
        st, why = land.check(d, data(d))
        self.assertEqual(st, land.UNCHECKED)
        self.assertIn("incomplete: fs_gap", why[0])


class TestLandCli(unittest.TestCase):
    def run_cli(self, *args):
        return subprocess.run([sys.executable, "-m", "lib.land", *args], cwd=ROOT, capture_output=True, text=True,
                              timeout=120)

    def test_final_state_line(self):
        p = self.run_cli("INA229AIDGS")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertTrue(p.stdout.splitlines()[-1].startswith("INA229AIDGS: footprint "), p.stdout)

    def test_path_and_json(self):
        p = self.run_cli("components/TexasInstruments/INA229AIDGS", "--json")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("footprint", json.loads(p.stdout))

    def test_unknown_part_exits_2(self):
        p = self.run_cli("NoSuchPart123")
        self.assertEqual(p.returncode, 2)
        self.assertIn("NoSuchPart123", p.stderr)


if __name__ == "__main__":
    unittest.main()
