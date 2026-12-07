"""Tests for lib/land.py (land-pattern check v1), lib/label.py (maturity labels v1), the label fields in lib.check and
scaffold --quick / --stock-footprint (docs/spec/labels.md)."""

import contextlib
import io
import shutil
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import scaffold as sc  # noqa: E402
from lib import check, label, land  # noqa: E402


def pad(n, x, y, w, h, rot=None):
    at = f"(at {x} {y}{'' if rot is None else ' ' + str(rot)})"
    return f'(pad "{n}" smd rect {at} (size {w} {h}) (layers "F.Cu" "F.Mask" "F.Paste"))'


def soic8(pitch=1.27, span=5.4, w=0.6, h=1.55, ep=None):
    """Two horizontal rows of four pads (pins 1-4 bottom, 5-8 top), pads long in y; optional exposed pad 9."""
    ps = [pad(i + 1, round((i - 1.5) * pitch, 4), span / 2, w, h) for i in range(4)]
    ps += [pad(8 - i, round((i - 1.5) * pitch, 4), -span / 2, w, h) for i in range(4)]
    if ep:
        ps.append(pad(9, 0, 0, *ep))
    return "(footprint \"T\"\n" + "\n".join(ps) + "\n)\n"


def row(key, unit="mm", **v):
    vals = "\n".join(f"{k} = {x}" for k, x in v.items())
    return (f'[param.{key}]\nname = "{key}"\nkind = "mechanical"\nscope = "na"\nunit = "{unit}"\n{vals}\n'
            f'conditions = "-"\ncite = "DS p.1, Land pattern, {key}"\n')


def part_dir(root, fp_text, land_map=None, rows="", part_extra=""):
    d = Path(root) / "components" / "Acme" / "T1"
    d.mkdir(parents=True, exist_ok=True)
    (d / "T1.kicad_mod").write_text(fp_text)
    lm = "" if land_map is None else "[land]\n" + "".join(f'{q} = "{k}"\n' for q, k in land_map.items())
    (d / "component.toml").write_text(f'[part]\nvalue = "T1"\nkicad_footprint = "T1.kicad_mod"\n{part_extra}\n{lm}\n{rows}')
    return d


def data(d):
    return tomllib.loads((Path(d) / "component.toml").read_text())


SOIC_ROWS = (row("lp_w", typ=0.6) + row("lp_l", typ=1.55) + row("lp_pitch", typ=1.27) + row("lp_span", typ=5.4))
SOIC_MAP = {"pad_w": "lp_w", "pad_l": "lp_l", "pitch": "lp_pitch", "row_span": "lp_span"}


class TestMeasure(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def measure(self, text):
        f = self.root / "f.kicad_mod"
        f.write_text(text)
        return land.measure(f)

    def test_soic(self):
        dims, problems = self.measure(soic8())
        self.assertEqual(problems, [])
        self.assertEqual(dims, {"pad_count": 8, "pad_w": 0.6, "pad_l": 1.55, "pitch": 1.27, "pad_gap": 0.67,
                                "row_span": 5.4, "row_gap": 3.85, "row_outer": 6.95})

    def test_exposed_pad(self):
        dims, problems = self.measure(soic8(ep=(2.4, 3.1)))
        self.assertEqual(problems, [])
        self.assertEqual((dims["pad_count"], dims["ep_w"], dims["ep_l"]), (9, 2.4, 3.1))

    def test_rotation_swaps_size(self):
        dims, _ = self.measure("(footprint \"R\"\n" + pad(1, -0.75, 0, 0.9, 0.8, 90) + pad(2, 0.75, 0, 0.9, 0.8, 90) + ")")
        self.assertEqual((dims["pad_w"], dims["pad_l"], dims["pitch"]), (0.8, 0.9, 1.5))

    def test_unsupported(self):
        _, p = self.measure("(footprint \"S\"\n" + pad(1, 0, 0, 1, 1) + pad(2, 2, 0, 1, 1) + ")")
        self.assertIn("square", p[0])
        _, p = self.measure(soic8().replace("(size 0.6 1.55)", "(size 0.7 1.55)", 1))
        self.assertIn("signal pad sizes", p[0])

    def test_real_footprint_ina229(self):
        dims, problems = land.measure(ROOT / "components/TexasInstruments/INA229AIDGS/INA229AIDGS.kicad_mod")
        self.assertEqual(problems, [])
        self.assertEqual((dims["pad_count"], dims["pitch"], dims["row_span"]), (10, 0.5, 4.4))


class TestLandCheck(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def state(self, **kw):
        d = part_dir(self.root, kw.pop("fp", soic8()), **kw)
        return land.check(d, data(d))

    def test_no_map_unchecked(self):
        self.assertEqual(self.state()[0], land.UNCHECKED)

    def test_stock_placeholder(self):
        st, why = self.state(part_extra='footprint_source = "kicad-stock:Package_SO:SOIC-8"')
        self.assertEqual(st, land.PLACEHOLDER)
        self.assertIn("Package_SO:SOIC-8", why[0])

    def test_verified_typ(self):
        self.assertEqual(self.state(land_map=SOIC_MAP, rows=SOIC_ROWS), (land.VERIFIED, []))

    def test_verified_with_stock_footprint(self):
        st, _ = self.state(land_map=SOIC_MAP, rows=SOIC_ROWS, part_extra='footprint_source = "kicad-stock:A:B"')
        self.assertEqual(st, land.VERIFIED)

    def test_diff_names_quantity(self):
        st, why = self.state(land_map=SOIC_MAP, rows=SOIC_ROWS.replace("typ = 1.27", "typ = 1.25"))
        self.assertEqual(st, land.DIFF)
        self.assertEqual(why, ["pitch (lp_pitch): datasheet 1.25 +/- 0.01, footprint 1.27"])

    def test_range_rows(self):
        rows = row("a", min=0.5, max=0.7) + row("b", min=1.5, max=1.6) + row("c", min=0.6, max=0.7) + row("d", min=3.8, max=3.9)
        m = {"pad_w": "a", "pad_l": "b", "pad_gap": "c", "row_gap": "d"}
        self.assertEqual(self.state(land_map=m, rows=rows)[0], land.VERIFIED)
        st, why = self.state(land_map=m, rows=rows.replace("min = 3.8", "min = 3.86"))
        self.assertEqual(st, land.DIFF)
        self.assertIn("row_gap (d): datasheet 3.86 to 3.9, footprint 3.85", why)

    def test_incomplete_map_unchecked(self):
        st, why = self.state(land_map={"pad_w": "lp_w"}, rows=SOIC_ROWS)
        self.assertEqual(st, land.UNCHECKED)
        self.assertIn("pitch or pad_gap", why[0])

    def test_exposed_pad_must_be_mapped(self):
        st, why = self.state(fp=soic8(ep=(2.4, 3.1)), land_map=SOIC_MAP, rows=SOIC_ROWS)
        self.assertEqual(st, land.UNCHECKED)
        self.assertIn("ep_w", why[0])

    def test_pad_count_exact(self):
        rows = SOIC_ROWS + row("n", unit="", typ=10)
        st, why = self.state(land_map={**SOIC_MAP, "pad_count": "n"}, rows=rows)
        self.assertEqual(st, land.DIFF)
        self.assertIn("pad_count (n): datasheet 10 +/- 0, footprint 8", why)

    def test_real_mlcc_rows_with_a_map(self):
        """GCM155's own land rows (min/max, DS letters a, b, c) against its own footprint, through a [land] map."""
        src = ROOT / "components/Murata/GCM155"
        d = self.root / "GCM155"
        shutil.copytree(src, d)
        raw = data(d)
        raw["land"] = {"pad_gap": "land_a", "pad_w": "land_b", "pad_l": "land_c"}
        self.assertEqual(land.check(d, raw), (land.VERIFIED, []))


class TestLabel(unittest.TestCase):
    def test_line_format(self):
        lab = {"maturity": "DRAFT", "footprints": ["DIFF", "DIFF", "VERIFIED", "UNCHECKED"],
               "counts": {"draft_parts": 4, "unstamped_rows": 210, "unstamped_formulas": 3, "reqs": 9, "reqs_unchecked": 1}}
        self.assertEqual(label.line(lab), "DRAFT · fp 2 DIFF, 1 UNCHECKED · 4 draft parts · 210 unstamped rows · "
                                          "3 unstamped formulas · 1 of 9 reqs UNCHECKED")
        self.assertEqual(label.line({"maturity": "REVIEWED", "footprint": "VERIFIED", "counts": {}}),
                         "REVIEWED · fp VERIFIED")

    def test_lowest(self):
        self.assertEqual(label.lowest(["REVIEWED", "CHECKED"]), "CHECKED")
        self.assertEqual(label.lowest([]), "DRAFT")

    def test_existing_part_is_draft_for_its_footprint(self):
        # a part with no [land] map: the footprint stays UNCHECKED
        with tempfile.TemporaryDirectory() as t:
            lab = label.part_label(part_dir(t, soic8()), Path(t), gates=False)
        self.assertEqual((lab["maturity"], lab["footprint"]), ("DRAFT", "UNCHECKED"))
        # the unstamped-row count follows the live stamp files (pad rows are revoked until re-checked), so it is not pinned here
        self.assertEqual(lab["reasons"], ["footprint UNCHECKED"])

    def test_part_maturity_rules(self):
        with tempfile.TemporaryDirectory() as t:
            root = Path(t)
            d = part_dir(root, soic8(), land_map=SOIC_MAP, rows=SOIC_ROWS)
            lab = label.part_label(d, root, gates=False)
            self.assertEqual((lab["maturity"], lab["footprint"]), ("CHECKED", "VERIFIED"))
            self.assertTrue(lab["reasons"][0].endswith("unstamped rows that matter"))
            d = part_dir(root, soic8(), land_map=SOIC_MAP, rows=SOIC_ROWS.replace("typ = 0.6", 'typ = 0.6\nsource = "text"'))
            lab = label.part_label(d, root, gates=False)
            self.assertEqual(lab["maturity"], "DRAFT")
            self.assertIn("1 text-derived rows", lab["reasons"])
            d = part_dir(root, soic8(), land_map=SOIC_MAP, rows=SOIC_ROWS, part_extra="quick = true")
            self.assertIn("quick import: not fully extracted", label.part_label(d, root, gates=False)["reasons"])

    def test_composite_lowest_input(self):
        with tempfile.TemporaryDirectory() as t:
            rows = {"T1:k": {"dir": str(part_dir(t, soic8())), "review_key": "k", "reason": None}}
            lab = label.composite(rows, gates=False)
            self.assertEqual((lab["maturity"], lab["draft_parts"]), ("DRAFT", ["T1"]))
            self.assertEqual(label.line(lab), "DRAFT · fp UNCHECKED · 1 draft parts")
            lab = label.composite(rows, extra_draft=["report stale"], gates=False)
            self.assertEqual(lab["reasons"][0], "report stale")

    def test_cli_exit_zero(self):
        out = io.StringIO()
        with tempfile.TemporaryDirectory() as t:
            part_dir(t, soic8())
            with contextlib.redirect_stdout(out):
                self.assertEqual(label.main(["T1"], root=Path(t)), 0)
        self.assertTrue(out.getvalue().startswith("T1: DRAFT · fp UNCHECKED"), out.getvalue())


class TestCheckFields(unittest.TestCase):
    def test_label_fields(self):
        f = check.check_label_fields({"quick": "yes", "footprint_source": "kicad:X"},
                                     {"a": {"source": "ocr", "unit": "mm", "typ": 1}}, {"pad_w": "a", "bogus": "a",
                                                                                         "pitch": "nope", "tol": -1})
        msgs = "\n".join(m for _, m in f)
        for want in ("quick must be true or false", "footprint_source 'kicad:X'", "source 'ocr'",
                     "[land] bogus: not one of", '[land] pitch = "nope": no [param.nope]', "[land] tol"):
            self.assertIn(want, msgs)
        self.assertEqual(check.check_label_fields({"quick": True, "footprint_source": "kicad-stock:L:N"},
                                                  {"a": {"unit": "mm", "min": 1, "max": 2}}, {"pad_w": "a"}), [])

    def test_land_row_needs_mm(self):
        f = check.check_label_fields({}, {"a": {"unit": "um", "typ": 1}}, {"pad_w": "a"})
        self.assertIn('needs unit "mm"', f[0][1])


class TestQuickScaffold(unittest.TestCase):
    SYM = ('(kicad_symbol_lib (version 20251024) (symbol "Q1" (symbol "Q1_1_1" '
           '(pin input line (at 0 0 0) (length 2.54) (name "IN" (effects (font (size 1.27 1.27)))) '
           '(number "1" (effects (font (size 1.27 1.27))))) '
           '(pin power_in line (at 0 2.54 0) (length 2.54) (name "GND" (effects (font (size 1.27 1.27)))) '
           '(number "2" (effects (font (size 1.27 1.27))))))))\n')

    def test_quick_with_stock_footprint(self):
        with tempfile.TemporaryDirectory() as t:
            root = Path(t)
            (root / "docs/vendor/Q1").mkdir(parents=True)
            (root / "docs/vendor/Q1/q1.kicad_sym").write_text(self.SYM)
            stock = root / "kicad/footprints/Package_SO.pretty"
            stock.mkdir(parents=True)
            (stock / "SOIC-8.kicad_mod").write_text(soic8())
            rc, lines = sc.scaffold(root, "Acme", "Q1", "https://example.com/q1.pdf", quick=True,
                                    stock="Package_SO:SOIC-8", kicad_dir=str(root / "kicad/footprints"))
            self.assertEqual(rc, 0, lines)
            self.assertIn("footprint | PLACEHOLDER | KiCad stock Package_SO:SOIC-8 -> Q1.kicad_mod", lines)
            self.assertTrue(lines[-1].endswith("1 PLACEHOLDER, 0 FAIL"))
            raw = tomllib.loads((root / "components/Acme/Q1/component.toml").read_text())
            self.assertIs(raw["part"]["quick"], True)
            self.assertEqual(raw["part"]["footprint_source"], "kicad-stock:Package_SO:SOIC-8")
            self.assertEqual([(p["number"], p["name"]) for p in raw["pin"]], [("1", "IN"), ("2", "GND")])
            d = root / "components/Acme/Q1"
            self.assertEqual(land.check(d, raw)[0], land.PLACEHOLDER)

    def test_stock_missing_fails_closed(self):
        with tempfile.TemporaryDirectory() as t:
            root = Path(t)
            (root / "docs/vendor/Q1").mkdir(parents=True)
            (root / "docs/vendor/Q1/q1.kicad_sym").write_text(self.SYM)
            (root / "kicad").mkdir()
            rc, lines = sc.scaffold(root, "Acme", "Q1", "https://example.com/q1.pdf", stock="Package_SO:NOPE",
                                    kicad_dir=str(root / "kicad"))
            self.assertEqual(rc, 1)
            self.assertFalse((root / "components/Acme/Q1").exists())

    def test_quick_relaxes_calc_warnings_only(self):
        with tempfile.TemporaryDirectory() as t:
            d = Path(t) / "Q1"
            d.mkdir()
            (d / "component.toml").write_text('[part]\nvalue = "Q1"\nquick = true\n')
            levels = {m: lvl for lvl, m in check.check_component(d)}
            self.assertEqual(levels.get("no calc.py"), "DRAFT")
            self.assertEqual(levels.get("[part] missing field 'mpn'"), "ERROR")


if __name__ == "__main__":
    unittest.main()
