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
