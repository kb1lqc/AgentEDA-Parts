"""verified field: loader, the used/unverified input record, and the lib.check format rule."""

import shutil
import tempfile
import unittest
from pathlib import Path

import lib
from lib import rules
from lib.check import check_component
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent / "fixtures"))
import stampfix as SF  # noqa: E402
from lib import stamps  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


class Verified(unittest.TestCase):
    def setUp(self):
        lib.reset_inputs()
        self.addCleanup(lib.reset_inputs)

    def test_loaded_and_recorded(self):
        p = lib.load("TexasInstruments/TPS48000QDGXQ1")
        key = next(k for k, v in p.params.items() if v.verified)
        self.assertRegex(p.param(key).verified, rules.VERIFIED_RE)
        self.assertEqual(lib.used_inputs(), [f"TPS48000QDGXQ1:{key}"])
        self.assertEqual(lib.unverified_inputs(), [])

    def test_unverified_row_is_listed(self):
        p = lib.load("TexasInstruments/TPS48000QDGXQ1")
        key = next(k for k, v in p.params.items() if not v.verified)
        p.param(key)
        self.assertEqual(lib.unverified_inputs(), [f"TPS48000QDGXQ1:{key}"])
        lib.reset_inputs()
        self.assertEqual(lib.unverified_inputs(), [])

    def test_inputs_and_series_record(self):
        w = lib.load("Vishay/WSK2512")
        w.inputs("resistance_worst")  # tcr, aging, aging_abs rows
        used = {"WSK2512:tcr_5m_200m", "WSK2512:perf_load_life", "WSK2512:perf_offset_ohm"}
        self.assertEqual(set(lib.used_inputs()), used)
        self.assertEqual(lib.unverified_inputs(), sorted(k for k in used if not w.params[k.split(":")[1]].verified))
        lib.reset_inputs()
        w.series("no_such_prefix")
        self.assertEqual(lib.used_inputs(), [])

    def test_catalog_rows_stamped_as_export(self):
        c = lib.load("Murata/GCM188")
        row = c.catalog()[0]
        from lib.capacitor import selection_params
        for prm in selection_params(row, "2026-11-24"):  # the date of the group's human export-check stamp
            self.assertRegex(prm.verified, rules.VERIFIED_RE)
            self.assertTrue(prm.verified.startswith("manufacturer-export 2026-11-24 "))
        for prm in selection_params(row):  # no stamp: unverified, whatever the cite says
            self.assertIsNone(prm.verified)

    def test_verdict_and_section(self):
        p = lib.load("TexasInstruments/TPS48000QDGXQ1")
        self.assertEqual(lib.verdict(False), "FAIL")
        p.param(next(k for k, v in p.params.items() if v.verified))
        self.assertEqual(lib.verdict(True), "PASS")
        self.assertIn("every one carries", "\n".join(lib.inputs_section()))
        bad = next(k for k, v in p.params.items() if not v.verified)
        p.param(bad)
        self.assertEqual(lib.verdict(True), "PASS")  # the label carries input maturity (docs/spec/labels.md)
        self.assertIn(f"- `TPS48000QDGXQ1:{bad}`", lib.inputs_section())

    def test_unverified_is_sticky(self):
        p = lib.load("TexasInstruments/TPS48000QDGXQ1")
        key = next(k for k, v in p.params.items() if not v.verified)
        p.param(key)
        import dataclasses
        stamped = dataclasses.replace(p.params[key], verified="x 2026-11-18 test")
        q = dataclasses.replace(p, params={**p.params, key: stamped})
        q.param(key)  # a later verified read of the same key
        self.assertEqual(lib.unverified_inputs(), [f"TPS48000QDGXQ1:{key}"])

    def test_selection_keys_do_not_collide(self):
        c = lib.load("Murata/GCM188")
        rows = c.catalog()
        x7r = next(r for r in rows if r.dielectric == "X7R")
        c0g = next(r for r in rows if r.dielectric == "C0G")
        a = c.select(x7r.capacitance, x7r.rated_voltage, "X7R", x7r.tolerance)
        b = c.select(c0g.capacitance, c0g.rated_voltage, "C0G", c0g.tolerance)
        a.part.param("tc"); b.part.param("tc")
        used = lib.used_inputs()
        for want in (f"GCM188[{x7r.value}]:capacitance", f"GCM188[{x7r.value}]:rated_v", f"GCM188[{x7r.value}]:tc_x7r",
                     f"GCM188[{c0g.value}]:capacitance", f"GCM188[{c0g.value}]:tc_c0g"):
            self.assertIn(want, used)

    def test_no_verified_in_the_package(self):
        for v in ("jd 2026-11-20 page image", "human:jd 2026-11-20 row 0123456789ab", "yes"):
            self.assertEqual([f.rule for f in rules.verified_findings({"param": {"a": {"verified": v}}})],
                             ["verified-in-toml"], v)
            self.assertEqual([f.rule for f in rules.verified_findings({"param": {}, "pinout": {"verified": v}})],
                             ["verified-in-toml"], v)
        self.assertEqual(rules.verified_findings({"param": {"a": {"typ": 1}}}), [])

    def test_machine_stamp_format_rule(self):
        with tempfile.TemporaryDirectory() as t:
            d = Path(t) / "WSK2512"
            shutil.copytree(ROOT / "components" / "Vishay" / "WSK2512", d)
            for bad in ("checked", "jd 20261120 page image", "jd 2026-11-20", "jd 2026-13-45 page image",
                        "human:jd 2026-11-20 row 0123456789ab"):
                SF.put(d, "weight", "jd 2026-11-20 page image")
                (d / "review" / "machine.toml").write_text('[row.weight]\nverified = "%s"\n' % bad)
                errs = [m for lvl, m in stamps.problems(d) if lvl == "ERROR"]
                self.assertTrue(any("machine.toml [row.weight]" in m for m in errs), (bad, errs))
            SF.put(d, "weight", "jd 2026-11-20 page image")
            self.assertEqual([m for lvl, m in stamps.problems(d) if lvl == "ERROR"], [])


class LedgerStale(unittest.TestCase):
    def setUp(self):
        lib.reset_inputs()
        self.addCleanup(lib.reset_inputs)

    def make(self, d, state):
        """A machine-stamped vref whose state comes out as `state`: the ledger holds only the row hash; machine.toml pins
        the stamp to the current hash (MACHINE_CHECKED) or to another one (STALE)."""
        copy = Path(d) / "LDO1"
        shutil.copytree(ROOT / "tests" / "fixtures" / "Acme" / "LDO1", copy)
        SF.put(copy, "vref", "bob 2026-01-01 page image")  # review state beside a copy outside a repo: <copy>/review/
        h = SF.M.current_hashes(copy)["vref"]
        (copy / "review" / "review.toml").write_text(f'[inputs]\n[row.vref]\nhash = "{h}"\n')
        if state == "STALE":
            mf = copy / "review" / "machine.toml"
            mf.write_text(mf.read_text().replace(h[:12], "0" * 12))
        self.assertEqual(SF.S.ledger(copy)["row"]["vref"]["state"], state)
        return copy

    def test_stale_counts_unverified(self):
        for state, bad in (("STALE", True), ("MACHINE_CHECKED", False)):
            lib.reset_inputs()
            with tempfile.TemporaryDirectory() as d:
                lib.load(str(self.make(d, state))).param("vref")
            self.assertEqual(lib.unverified_inputs(), ["LDO1:vref"] if bad else [], state)

    def test_no_ledger_no_effect(self):
        with tempfile.TemporaryDirectory() as d:
            copy = self.make(d, "STALE")
            (copy / "review" / "review.toml").unlink()  # no ledger; the machine stamp stays
            lib.load(str(copy)).param("vref")
        self.assertEqual(lib.unverified_inputs(), [])


class HumanReview(unittest.TestCase):
    """lib.human_review_needed: a row is human-checked only with a `human:` stamp and a ledger state that is not bad."""

    def setUp(self):
        lib.reset_inputs()
        self.addCleanup(lib.reset_inputs)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.d = Path(self.tmp.name) / "LDO1"
        shutil.copytree(ROOT / "tests" / "fixtures" / "Acme" / "LDO1", self.d, ignore=shutil.ignore_patterns("__pycache__"))

    def stamp(self, key, stamp):
        SF.put(self.d, key, stamp)

    def ledger(self, **states):
        (self.d / "review").mkdir(exist_ok=True)
        rows = "".join(f'[row.{k}]\nstate = "{v}"\nimage = ""\nimage_sha256 = ""\n' for k, v in states.items())
        (self.d / "review" / "review.toml").write_text('[inputs]\npdf_sha256 = "x"\n' + rows)

    def test_reasons(self):
        self.stamp("vref", "human:bob 2026-11-20 row 0123456789ab")
        self.stamp("vos", "sonnet-audit 2026-11-18 blind reading")
        self.stamp("vin_abs", "bob 2026-11-20 page-image ds_review abc")
        p = lib.load(str(self.d))
        for k in ("vref", "vos", "vin_abs", "gain_err"):
            p.param(k)
        got = {e["key"]: e["reason"] for e in lib.human_review_needed()}
        # vref: a human stamp with no ledger row; a who without the human: prefix is a machine stamp
        self.assertEqual(got, {"vref": "no review record", "vos": "machine stamp", "vin_abs": "machine stamp",
                               "gain_err": "no stamp"})
        e = next(e for e in lib.human_review_needed() if e["key"] == "gain_err")
        self.assertEqual((e["input"], e["value"], e["dir"], e["ref"], e["review_key"], e["state"]),
                         ("LDO1:gain_err", "LDO1", str(self.d), "LDO1:gain_err", "gain_err", None))
        self.assertTrue(e["cite"].startswith("DS p."))
        lib.reset_inputs()
        self.assertEqual(lib.human_review_needed(), [])

    def test_ledger_state_comes_from_the_stamp(self):
        """The state is read from the stamp against the ledger's row hash; a state written into the ledger counts for
        nothing (lib.check fails it)."""
        h = SF.M.current_hashes(self.d)["vref"]
        for h12, row, want in (("0123456789ab", h, ["STALE"]), (h[:12], h, []), (h[:12], None, ["no review record"])):
            lib.reset_inputs()
            self.stamp("vref", f"human:bob 2026-11-20 row {h12}")
            (self.d / "review").mkdir(exist_ok=True)
            (self.d / "review" / "review.toml").write_text(
                "[inputs]\n" + (f'[row.vref]\nhash = "{row}"\nstate = "STALE"\n' if row else ""))
            lib.load(str(self.d)).param("vref")
            self.assertEqual([e["reason"] for e in lib.human_review_needed()], want, (h12, row))

    def test_sticky(self):
        p = lib.load(str(self.d))
        p.param("vref")
        import dataclasses
        q = dataclasses.replace(p, params={**p.params, "vref": dataclasses.replace(p.params["vref"], verified="human:x 2026-11-20 y")})
        q.param("vref")
        self.assertEqual([e["reason"] for e in lib.human_review_needed()], ["no stamp"])

    def test_family_series_and_selection_rows(self):
        # This test reads real components, whose rows people stamp over time. It checks how a row read maps to its
        # review record (review_key, ref), not which rows are still unreviewed: so every `human:` stamp is read as
        # absent here, and a newly human-checked row cannot make the test fail.
        from unittest import mock
        import lib.component as comp
        real = comp._review

        def unstamped(path, review_key, stamp, *a, **k):
            return real(path, review_key, None if str(stamp).startswith("human:") else stamp, *a, **k)

        patcher = mock.patch.object(comp, "_review", unstamped)
        patcher.start()
        self.addCleanup(patcher.stop)
        no_record = mock.patch.object(comp._cap, "export_stamp_date", lambda *a: None)  # the repo's record state varies
        no_record.start()
        self.addCleanup(no_record.stop)
        f = lib.load("AnalogDevices/LTC4364MS", variant="LTC4364CMS-1")
        f.param("dvsns_0c125c")  # variants.toml override: its own review row, not the shared one
        f.param("abs_vcc")
        c = lib.load("Murata/GCM188")
        x7r = next(r for r in c.catalog() if r.dielectric == "X7R")
        sel = c.select(x7r.capacitance, x7r.rated_voltage, "X7R", x7r.tolerance)
        sel.part.param("tc")
        sel.part.param("tolerance")
        lib.load("Vishay/WSK2512").tcr(10e-3)
        rows = {r["input"]: r for r in lib.human_review_needed()}
        ov = rows["LTC4364CMS-1:dvsns_0c125c"]
        self.assertEqual((ov["review_key"], ov["ref"]), ("variant.LTC4364CMS-1.dvsns_0c125c", None))
        self.assertEqual(rows["LTC4364CMS-1:abs_vcc"]["ref"], "LTC4364MS:abs_vcc")
        cap = rows[f"GCM188[{x7r.value}]:capacitance"]
        self.assertEqual((cap["review_key"], cap["ref"], cap["reason"]), (None, None, "no stamp"))  # export_stamp_date mocked None
        self.assertEqual(rows[f"GCM188[{x7r.value}]:tc_x7r"]["ref"], "GCM188:tc_x7r")
        self.assertEqual(rows[f"GCM188[{x7r.value}]:tolerance"]["review_key"], None)  # catalog row, not a TOML row
        self.assertEqual(rows["WSK2512:tcr_5m_200m"]["ref"], "WSK2512:tcr_5m_200m")
        self.assertEqual(set(rows) - set(lib.used_inputs()), set())

    def _gcm188_x7r(self):
        c = lib.load("Murata/GCM188")
        x7r = next(r for r in c.catalog() if r.dielectric == "X7R")
        return c.select(x7r.capacitance, x7r.rated_voltage, "X7R", x7r.tolerance)

    def _unstamp_human(self):
        from unittest import mock
        import lib.component as comp
        real = comp._review
        p = mock.patch.object(comp, "_review", lambda path, rk, stamp, *a, **k:
                              real(path, rk, None if str(stamp).startswith("human:") else stamp, *a, **k))
        p.start()
        self.addCleanup(p.stop)

    def test_derived_catalog_rows_are_checked_not_listed(self):
        from unittest import mock
        import lib.component as comp
        with mock.patch.object(comp._cap, "export_stamp_date", lambda *a: "2026-11-27"):  # a current record, either form
            sel = self._gcm188_x7r()
            for k in ("capacitance", "tolerance", "rated_v"):
                sel.part.param(k)
        label = f"GCM188[{sel.value}]"
        for k in ("capacitance", "tolerance", "rated_v"):
            self.assertEqual(comp._ROWS[f"{label}:{k}"]["reason"], comp.DERIVED, k)
        self.assertEqual([r for r in lib.human_review_needed() if r["value"] == label], [])

    def test_catalog_rows_without_a_record_need_check(self):
        from unittest import mock
        import lib.component as comp
        with mock.patch.object(comp._cap, "export_stamp_date", lambda *a: None):
            sel = self._gcm188_x7r()
            sel.part.param("tolerance")
        self.assertEqual({r["key"]: r["reason"] for r in lib.human_review_needed()}["tolerance"], "no stamp")

    def test_pdf_rows_of_a_series_still_need_the_human_stamp(self):
        """Every tc_* row and every `parts =` / `dielectric =` row of GCM188 is read from a PDF: a current export-check
        record never covers it; stripped of its human stamp it is listed."""
        from unittest import mock
        import lib.component as comp
        self._unstamp_human()
        for diel in ("X7R", "C0G"):
            c = lib.load("Murata/GCM188")
            r = next(r for r in c.catalog() if r.dielectric == diel)
            with mock.patch.object(comp._cap, "export_stamp_date", lambda *a: "2026-11-27"):
                sel = c.select(r.capacitance, r.rated_voltage, diel, r.tolerance)
            pdf_rows = [k for k, t in sel.part.raw["param"].items() if k in sel.part.params and
                        (k.startswith("tc_") or "parts" in t or "dielectric" in t)]
            self.assertTrue(any(k.startswith("tc_") for k in pdf_rows), diel)
            for k in pdf_rows:
                sel.part.param(k)
            listed = {e["key"]: e["reason"] for e in lib.human_review_needed() if e["value"] == f"GCM188[{sel.value}]"}
            for k in pdf_rows:
                self.assertIn(k, listed, f"{diel} {k} must need a human stamp")
                self.assertNotEqual(listed[k], comp.DERIVED)


if __name__ == "__main__":
    unittest.main()
