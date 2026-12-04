"""tools/mark_boxes.py: red outlines on a ds_review.py image."""
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import ds_review as R  # noqa: E402
import mark_boxes as M  # noqa: E402


class MarkBoxes(unittest.TestCase):
    def setUp(self):
        self.td = Path(tempfile.mkdtemp())
        w, h = 101, 51
        rows = [bytes([0xFF] * ((w + 1) // 2)) for _ in range(h)]
        self.src = self.td / "a.png"
        self.src.write_bytes(R.png_bytes(w, h, rows, []))

    def read_rgb(self, path):
        import struct
        import zlib
        data = path.read_bytes()
        ch = list(M._chunks(data))
        w, h = struct.unpack(">II", ch[0][1][:8])
        raw = zlib.decompress(b"".join(d for t, d in ch if t == b"IDAT"))
        s = 3 * w + 1
        return w, h, [raw[y * s + 1:(y + 1) * s] for y in range(h)]

    def test_outline_red_inside_untouched(self):
        out = self.td / "m.png"
        self.assertTrue(M.mark(self.src, [[20, 20, 60, 60]], out))
        w, h, rows = self.read_rgb(out)
        self.assertEqual((w, h), (101, 51))
        top = int(h * 0.20) - M.PAD
        self.assertEqual(rows[top][3 * 30:3 * 30 + 3], M.RED)
        self.assertEqual(rows[h // 2][3 * 40:3 * 40 + 3], b"\xff\xff\xff")  # inside the box
        self.assertEqual(rows[0][0:3], b"\xff\xff\xff")  # outside

    def test_deterministic(self):
        a, b = self.td / "a2.png", self.td / "b2.png"
        M.mark(self.src, [[10, 10, 50, 50]], a)
        M.mark(self.src, [[10, 10, 50, 50]], b)
        self.assertEqual(a.read_bytes(), b.read_bytes())

    def test_no_box_or_bad_source(self):
        out = self.td / "n.png"
        self.assertFalse(M.mark(self.src, [], out))
        self.assertFalse(out.exists())
        bad = self.td / "bad.png"
        bad.write_bytes(b"not a png")
        self.assertFalse(M.mark(bad, [[1, 1, 2, 2]], out))


if __name__ == "__main__":
    unittest.main()
