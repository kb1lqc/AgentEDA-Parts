"""lib/equations.py and tools/equations.py on a temp fixture (docs/spec/equations.md). Nothing here touches the repo's
own equations.toml; stamps are written into the temp copy only."""
import datetime
import json
import os
import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from lib import equations as E  # noqa: E402
from lib import check  # noqa: E402
from lib import readme  # noqa: E402
import importlib.util  # noqa: E402


def _tool(name):
    spec = importlib.util.spec_from_file_location(f"_tool_{name}", ROOT / "tools" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


EQ_TOOL, ROW_TOOL = _tool("equations"), _tool("stamp")

CALC = '''"""Fixture calc."""


def power(i, r):
    """Not a DS equation: P = I^2 R."""
    # a comment
    return i * i * r


def gain(rg):
    """G = 1 + 49.4 kohm / RG. DS p.20 Equation 1."""
    return 1 + 49.4e3 / rg


EXAMPLES = [
    ("gain", {"rg": 5.49e3}, 9.998, 1e-3, "DS p.20, Table 8-1, G = 10 row"),
]
'''

TOML = r"""[equation.power]
title = "Power in a resistor"
kind = "derived"
latex = [
  'P = I^{2}\,R',
]
cite = "not a datasheet equation; physical relation"
reuse_search = "find: power resistor current -> none found"

[equation.power.symbols]
i = { tex = 'I', meaning = "current", unit = "A" }
r = { tex = 'R', meaning = "resistance", unit = "ohm" }
result = { tex = 'P', meaning = "power", unit = "W" }

[equation.gain]
title = "Gain of the fixture amplifier"
kind = "datasheet"
latex = [
  'G = 1 + \dfrac{49.4\,\mathrm{k\Omega}}{R_G}',
]
cite = "DS p.20, Equation 1"
reuse_search = "find: gain amplifier -> none found"
unit_scale = [49400.0]

[equation.gain.symbols]
rg = { tex = 'R_G', meaning = "gain resistor", unit = "ohm" }
result = { tex = 'G', meaning = "gain", unit = "V/V" }
"""

DAY = datetime.date(2026, 11, 28)


class Fixture(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.object(E, "RUNNING_PYTHON", E.PINNED_PYTHON)  # states are tested as on the pinned Python
        patcher.start()
        self.addCleanup(patcher.stop)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.dir = self.root / "components" / "Mfr" / "Fx"
        self.dir.mkdir(parents=True)
        self.write(CALC, TOML)

    def write(self, calc=None, toml=None):
        if calc is not None:
            (self.dir / "calc.py").write_text(calc, encoding="utf-8")
        if toml is not None:
            (self.dir / "equations.toml").write_text(toml, encoding="utf-8")

    def edit(self, old, new, which="toml"):
        f = self.dir / ("equations.toml" if which == "toml" else "calc.py")
        text = f.read_text(encoding="utf-8")
        self.assertIn(old, text)
        f.write_text(text.replace(old, new, 1), encoding="utf-8")

    def eqs(self, import_module=False):
        return {e.fn: e for e in E.load_folder(self.dir, import_module)}

    def hash(self, fn="power"):
        return self.eqs()[fn].hash

    def stamp(self, fn, who="alice"):
        eq = self.eqs()[fn]
        E.write_stamp(eq.toml, fn, E.stamp_line(eq, who, DAY))


class Hash(Fixture):
    def test_loads_new_with_ids(self):
        eqs = self.eqs()
        self.assertEqual(sorted(eqs), ["gain", "power"])
        self.assertEqual(eqs["power"].id, "Fx.power")
        self.assertEqual({e.state for e in eqs.values()}, {"NEW"})
        self.assertEqual(eqs["power"].ref, "Fx:power")

    def test_hash_changes_on_equation_text_symbol_cite_and_code(self):
        base = self.hash()
        for old, new in [("P = I^{2}", "P = I^{3}"), ("meaning = \"current\"", "meaning = \"amps\""),
                         ("physical relation", "other relation"), ("title = \"Power", "title = \"Heat")]:
            self.write(CALC, TOML)
            self.edit(old, new)
            self.assertNotEqual(self.hash(), base, old)
        self.write(CALC, TOML)
        self.edit("return i * i * r", "return i * i * r * 2", "calc")
        self.assertNotEqual(self.hash(), base)

    def test_hash_unchanged_on_comment_and_formatting(self):
        base = self.hash()
        self.edit("    # a comment\n    return i * i * r", "    return (i *   i)*r  # moved comment", "calc")
        self.edit("def power(i, r):", "def power( i,r ):", "calc")
        self.assertEqual(self.hash(), base)

    def test_docstring_edit_leaves_hash_unchanged(self):
        base = self.hash()
        self.edit('"""Not a DS equation: P = I^2 R."""', '"""Rewritten prose.\n\n    More lines."""', "calc")
        self.assertEqual(self.hash(), base)
        self.edit('    """Rewritten prose.\n\n    More lines."""\n', "", "calc")  # no docstring at all
        self.assertEqual(self.hash(), base)
        self.edit("return i * i * r", "return i * i * r + 1", "calc")
        self.assertNotEqual(self.hash(), base)

    def test_other_function_edit_does_not_change_hash(self):
        base = self.hash()
        self.edit("49.4e3", "50e3", "calc")
        self.assertEqual(self.hash(), base)

    def test_verified_is_not_hashed(self):
        base = self.hash()
        self.stamp("power")
        self.assertEqual(self.hash(), base)


WSK_HASHES = {  # before private helpers entered the hash: a record without helpers must keep its hash exactly
    "dissipation": "506990dbfa2e9823dbfc63f0ca08b88d59c5cc4df9f362e3d882f3de8a62e399",
    "rated_power": "e5c6d781b80b95d237ca95da4944210b8c05dd118d0bbfe082d5761f373d60c4",
    "resistance_worst": "de21ba913066da5e7e3fd22f011f3b893956d16cfc7771b344a7132698529c8d",
    "sense_voltage": "e787cfa512e4cf75b0995fd90bd18985a1e2c36bf74a878cf5a95d44dae246fd",
}


class Helpers(Fixture):
    HELP = CALC.replace("return i * i * r", "return _sq(i) * r").replace("def power", "def _sq(x):\n    # c\n    return x * x\n\n\ndef power")

    def test_flag_and_wsk_hashes_unchanged(self):
        self.assertTrue(E.HASH_INCLUDES_PRIVATE)
        got = {e.fn: e.hash for e in E.load_folder(ROOT / "components" / "Vishay" / "WSK2512")}
        self.assertEqual(got, WSK_HASHES)

    def test_helper_edit_stales_caller_comment_edit_does_not(self):
        self.write(self.HELP)
        self.assertEqual([h[0] for h in self.eqs()["power"].helpers], ["_sq"])
        self.stamp("power")
        self.assertEqual(self.eqs()["power"].state, "HUMAN_VERIFIED")
        self.edit("    # c\n    return x * x", "    return (x *  x)  # moved comment", "calc")
        self.assertEqual(self.eqs()["power"].state, "HUMAN_VERIFIED")
        self.edit("return (x *  x)", "return x * x * 1.0000001", "calc")
        self.assertEqual(self.eqs()["power"].state, "STALE")
        self.assertEqual(self.eqs()["gain"].state, "NEW")

    def test_helper_is_hashed_transitively_and_shown(self):
        self.write(self.HELP.replace("return x * x", "return _cube(x) / x").replace("def _sq", "def _cube(x):\n    return x * x * x\n\n\ndef _sq"))
        eq = self.eqs(import_module=True)["power"]
        self.assertEqual([h[0] for h in eq.helpers], ["_cube", "_sq"])
        self.assertNotEqual(eq.hash, E.record_hash(eq.record, eq.src))
        self.assertIn("Private helper", E.card_html(eq))
        self.assertIn("_cube", E.page_markdown([eq]))


class Checks(Fixture):
    def test_signature_mismatch_is_fix_first(self):
        self.edit("def power(i, r):", "def power(i, r, k):", "calc")
        eq = self.eqs()["power"]
        self.assertEqual(eq.state, "FIX_FIRST")
        self.assertTrue(any("lack parameter" in m and "k" in m for m in eq.errors), eq.errors)

    def test_extra_symbol_and_missing_result(self):
        self.edit("r = { tex = 'R', meaning = \"resistance\", unit = \"ohm\" }\n",
                  "r = { tex = 'R', meaning = \"resistance\", unit = \"ohm\" }\nz = { tex = 'Z', meaning = \"z\", unit = \"1\" }\n")
        self.assertTrue(any("name no parameter" in m for m in self.eqs()["power"].errors))
        self.write(CALC, TOML)
        self.edit("result = { tex = 'P', meaning = \"power\", unit = \"W\" }\n", "")
        self.assertTrue(any("lack 'result'" in m for m in self.eqs()["power"].errors))

    def test_unquoted_tuple_key_names_the_quoting_slip(self):
        self.write(CALC.replace("return i * i * r", "return i * i * r, i * r"),
                   TOML.replace("result = { tex = 'P', meaning = \"power\", unit = \"W\" }",
                                "result.p = { tex = 'P', meaning = \"power\", unit = \"W\" }\n"
                                "result.v = { tex = 'V', meaning = \"voltage\", unit = \"V\" }"))
        eq = self.eqs()["power"]
        self.assertEqual(eq.state, "FIX_FIRST")
        self.assertTrue(any('quote the key: "result.p"' in m for m in eq.errors), eq.errors)
        self.assertFalse(any("needs tex" in m for m in eq.errors), eq.errors)

    def test_tuple_results_accept_named_elements(self):
        self.write(CALC.replace("return i * i * r", "return i * i * r, i * r"),
                   TOML.replace("result = { tex = 'P', meaning = \"power\", unit = \"W\" }",
                                "\"result.p\" = { tex = 'P', meaning = \"power\", unit = \"W\" }\n"
                                "\"result.v\" = { tex = 'V', meaning = \"voltage\", unit = \"V\" }"))
        self.assertEqual(self.eqs()["power"].errors, [])

    def test_missing_reuse_search_on_new_record_is_flagged(self):
        self.edit('reuse_search = "find: power resistor current -> none found"\n', "")
        eq = self.eqs()["power"]
        self.assertEqual(eq.state, "FIX_FIRST")
        self.assertTrue(any("reuse_search" in m for m in eq.errors))
        self.assertTrue(any("reuse_search" in m for lvl, m in check.equations.check_folder(self.dir)))

    def test_kind_and_cite_rules(self):
        self.edit('kind = "datasheet"', 'kind = "derived"')
        self.assertTrue(any("derived cite" in m for m in self.eqs()["gain"].errors))
        self.write(CALC, TOML)
        self.edit('kind = "derived"', 'kind = "datasheet"')
        errs = self.eqs()["power"].errors
        self.assertTrue(any("not a datasheet equation" in m for m in errs), errs)
        self.assertTrue(any("Not a DS equation" in m for m in errs), errs)

    def test_latex_dollar_unknown_field_and_missing_function(self):
        self.edit("'P = I^{2}\\,R'", "'$P$'")
        self.assertTrue(any("'$'" in m for m in self.eqs()["power"].errors))
        self.write(CALC, TOML)
        self.edit('cite = "DS p.20, Equation 1"', 'cite = "DS p.20, Equation 1"\nbogus = 1')
        self.assertTrue(any("unknown field 'bogus'" in m for m in self.eqs()["gain"].errors))
        self.write(CALC, TOML + "\n[equation.nope]\ntitle = 't'\n")
        self.assertTrue(any("not found" in m for m in self.eqs()["nope"].errors))

    def test_missing_records_lists_public_functions(self):
        self.write(None, TOML.split("\n[equation.gain]")[0] + "\n")
        self.assertEqual(E.missing_records(self.dir / "calc.py", self.dir / "equations.toml"), ["gain"])

    def test_numeric_literal_warning(self):
        self.assertEqual(self.eqs()["power"].warnings, [])
        self.assertEqual(self.eqs()["gain"].warnings, ["49400.0 (line 12)"])

    def test_lib_check_reports_findings_and_passes_clean(self):
        self.assertEqual(E.check_folder(self.dir), [])
        self.edit("def power(i, r):", "def power(i):", "calc")
        out = E.check_folder(self.dir)
        self.assertTrue(out and all(lvl == "ERROR" for lvl, _ in out))

    def test_real_wsk2512_records_have_no_findings(self):
        eqs = E.load_folder(ROOT / "components" / "Vishay" / "WSK2512")
        self.assertEqual(sorted(e.fn for e in eqs), ["dissipation", "rated_power", "resistance_worst", "sense_voltage"])
        self.assertEqual([(e.id, e.errors) for e in eqs if e.errors], [])


class Stamp(Fixture):
    def test_refused_under_claudecode(self):
        eq = self.eqs()["power"]
        self.assertEqual(E.stamp_refusal(eq, "alice", env={"CLAUDECODE": "1"}), E.AGENT)
        self.assertIsNone(E.stamp_refusal(eq, "alice", env={}))

    def test_cli_refused_under_claudecode_and_writes_nothing(self):
        before = (self.dir / "equations.toml").read_text(encoding="utf-8")
        r = subprocess.run([sys.executable, str(ROOT / "tools" / "equations.py"), "--root", str(self.root), "stamp",
                            "--who", "alice", "Fx:power"], capture_output=True, text=True,
                           env={**os.environ, "CLAUDECODE": "1"})
        self.assertEqual(r.returncode, 1)
        self.assertIn("CLAUDECODE", r.stdout)
        self.assertEqual((self.dir / "equations.toml").read_text(encoding="utf-8"), before)

    def run_cli(self, *extra, claudecode=True):
        env = {k: v for k, v in os.environ.items() if k != "CLAUDECODE"}
        env.update({"CLAUDECODE": "1"} if claudecode else {})
        return subprocess.run([sys.executable, str(ROOT / "tools" / "equations.py"), "--root", str(self.root), "stamp",
                               "--who", "alice", *extra, "Fx:power"], capture_output=True, text=True, env=env)

    def test_cli_approved_in_claude_code_writes_and_marks(self):
        r = self.run_cli("--approved-in-claude-code")
        if sys.version_info[:2] != E.PINNED_PYTHON:  # the subprocess is not patched: off the pin it still refuses
            self.assertEqual(r.returncode, 1)
            return
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("approved in Claude Code", r.stdout)
        line = next(x for x in (self.dir / "equations.toml").read_text(encoding="utf-8").split("\n")
                    if x.startswith("verified"))
        self.assertTrue(line.endswith(EQ_TOOL.MARK), line)
        self.assertEqual(self.eqs()["power"].state, "HUMAN_VERIFIED")
        self.assertEqual(self.eqs()["gain"].state, "NEW")

    def test_cli_flag_outside_claude_code_adds_no_mark(self):
        r = self.run_cli("--approved-in-claude-code", claudecode=False)
        if sys.version_info[:2] != E.PINNED_PYTHON:
            return
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertNotIn(EQ_TOOL.MARK, (self.dir / "equations.toml").read_text(encoding="utf-8"))

    def test_mark_is_the_row_stamp_mark(self):
        self.assertEqual(EQ_TOOL.MARK, ROW_TOOL.MARK)

    def test_refused_unless_new_or_stale(self):
        self.assertIsNone(E.stamp_refusal(self.eqs()["power"], "alice", env={}))
        self.write(CALC, TOML.replace('reuse_search = "find: power', 'verified = "machine check"\nreuse_search = "find: power', 1))
        self.assertEqual(self.eqs()["power"].state, "MACHINE_ONLY")
        self.assertIsNone(E.stamp_refusal(self.eqs()["power"], "alice", env={}))  # a human may stamp it
        self.write(CALC, TOML)
        self.stamp("power")
        self.assertIn("HUMAN_VERIFIED", E.stamp_refusal(self.eqs()["power"], "alice", env={}))
        self.edit("def power(i, r):", "def power(i):", "calc")
        why = E.stamp_refusal(self.eqs()["power"], "alice", env={})
        self.assertIn("FIX_FIRST", why)
        self.assertIn("one GitHub login", E.stamp_refusal(self.eqs()["gain"], "al ice", env={}))

    def test_other_python_shows_unknown_warns_and_refuses_stamp(self):
        with mock.patch.object(E, "RUNNING_PYTHON", (3, 11)):
            self.assertIn("3.12", E.version_warning())
            eqs = self.eqs()
            self.assertEqual({e.state for e in eqs.values()}, {"UNKNOWN"})
            self.assertIn("refused", E.stamp_refusal(eqs["power"], "alice", env={}))
            self.assertEqual(E.check_folder(self.dir), [])  # findings are version independent; verify does not fail
            self.assertIn("UNKNOWN", E.page_html(list(eqs.values())))
            self.assertNotIn('class="tick"', E.page_html(list(eqs.values())))
            self.assertIn("WARN", E.page_markdown(list(eqs.values())))
        self.assertIsNone(E.version_warning())

    def test_stamp_made_on_pinned_python_is_unknown_elsewhere_not_verified(self):
        self.stamp("power")
        with mock.patch.object(E, "RUNNING_PYTHON", (3, 14)):
            self.assertEqual(self.eqs()["power"].state, "UNKNOWN")
        self.assertEqual(self.eqs()["power"].state, "HUMAN_VERIFIED")

    def test_stamp_verifies_then_stales_after_code_edit(self):
        self.stamp("power")
        eq = self.eqs()["power"]
        self.assertEqual(eq.state, "HUMAN_VERIFIED")
        self.assertEqual(eq.record["verified"], f"human:alice 2026-11-28 equation-review Fx.power hash {eq.hash[:12]}")
        self.edit("return i * i * r", "return i * i * r * 2", "calc")
        self.assertEqual(self.eqs()["power"].state, "STALE")
        self.assertEqual(E.stamp_refusal(self.eqs()["power"], "alice", env={}), None)

    def test_stale_after_record_edit_and_restamp_replaces_line(self):
        self.stamp("power")
        self.edit("physical relation", "other relation")
        self.assertEqual(self.eqs()["power"].state, "STALE")
        self.stamp("power", who="bob")
        text = (self.dir / "equations.toml").read_text(encoding="utf-8")
        self.assertEqual(text.count("verified ="), 1)
        self.assertEqual(self.eqs()["power"].state, "HUMAN_VERIFIED")
        self.assertEqual(self.eqs()["gain"].state, "NEW")  # the other record is untouched

    def test_stamp_for_other_id_and_machine_stamp(self):
        self.stamp("power")
        self.edit("equation-review Fx.power", "equation-review Fx.gain")
        eq = self.eqs()["power"]
        self.assertEqual(eq.state, "FIX_FIRST")
        self.assertTrue(any("not this equation" in m for m in eq.errors))
        self.write(CALC, TOML.replace('reuse_search = "find: power', 'verified = "machine check 2026-11-28"\nreuse_search = "find: power', 1))
        self.assertEqual(self.eqs()["power"].state, "MACHINE_ONLY")

    def test_other_bytes_kept(self):
        self.stamp("power")
        text = (self.dir / "equations.toml").read_text(encoding="utf-8")
        lines = [ln for ln in text.split("\n") if not ln.startswith("verified =")]
        self.assertEqual("\n".join(lines), TOML)


class Find(Fixture):
    def test_known_match_ranks_first(self):
        eqs = list(self.eqs().values())
        got = E.find(["power", "current"], eqs)
        self.assertEqual(got[0][1].id, "Fx.power")
        self.assertEqual(got[0][0], 2)
        self.assertEqual(E.find(["gain"], eqs)[0][1].id, "Fx.gain")
        self.assertEqual(E.find(["gain", "resistor"], eqs)[0][1].id, "Fx.gain")  # gain matches both terms
        self.assertEqual(E.find(["zzz"], eqs), [])

    def test_limit_and_lines(self):
        eqs = list(self.eqs().values()) * 6
        self.assertEqual(len(E.find(["a"], eqs)), 8)
        self.assertEqual(E.find_lines(["zzz"], eqs), ["no equation matches"])

    def test_searches_latex_unit_and_meaning(self):
        eqs = list(self.eqs().values())
        self.assertEqual(E.find(["dfrac"], eqs)[0][1].id, "Fx.gain")
        self.assertEqual(E.find(["V/V"], eqs)[0][1].id, "Fx.gain")
        self.assertEqual(E.find(["resistance"], eqs)[0][1].id, "Fx.power")

    def test_index_rows(self):
        rows = E.index_rows(list(self.eqs().values()), {"Fx.power": "BlockA"})
        self.assertEqual([r["id"] for r in rows], ["Fx.gain", "Fx.power"])
        self.assertEqual(rows[1]["unit"], "W")
        self.assertEqual(rows[1]["symbols"], "i, r")
        self.assertIn("BlockA", E.index_markdown(rows))


class Page(Fixture):
    def test_page_has_latex_and_examples(self):
        eqs = list(self.eqs(import_module=True).values())
        html, md = E.page_html(eqs, "T"), E.page_markdown(eqs, "T")
        for eq in eqs:
            for line in eq.record["latex"]:
                self.assertIn(E._h(line), html)
                self.assertIn("$$\n" + line + "\n$$", md)
        for page in (html, md):
            self.assertIn("rg=5490", page)          # the EXAMPLES inputs
            self.assertIn("9.998", page)  # the datasheet value
            self.assertIn("DS p.20, Table 8-1, G = 10 row", page)
        self.assertNotIn("<script src", html)
        self.assertNotIn("http", html)
        self.assertNotIn("katex", html.lower())
        self.assertIn("localStorage", html)
        self.assertIn("stamp-cmd", html)
        self.assertIn("python3 tools/equations.py stamp Fx:gain Fx:power", md)

    def test_derived_has_no_examples_and_fix_first_has_no_tick(self):
        self.write(CALC.replace('("gain", {"rg"', '("power", {"i": 2.0, "r": 3.0}, 12.0, 1e-9, "fixture row"), ("gain", {"rg"'))
        self.edit("def power(i, r):", "def power(i):", "calc")
        eqs = list(self.eqs(import_module=True).values())
        html = E.page_html(eqs)
        self.assertNotIn("fixture row", html)          # derived kind: no EXAMPLES
        self.assertIn("name no parameter", html)
        self.assertEqual(html.count('class="tick"'), 1)  # only gain; power is FIX_FIRST

    def test_card_without_tick_and_state_override(self):
        eqs = self.eqs(import_module=True)
        with_tick = E.card_html(eqs["gain"])
        self.assertIn('class="tick"', with_tick)
        self.assertEqual(with_tick, E.card_html(eqs["gain"], by_id={}))
        self.assertNotIn('class="tick"', E.card_html(eqs["gain"], tick=False))
        self.assertIn("HUMAN_VERIFIED", E.card_html(eqs["gain"], state="HUMAN_VERIFIED"))
        self.assertNotIn('class="tick"', E.card_html(eqs["gain"], state="HUMAN_VERIFIED"))
        self.assertEqual(eqs["gain"].state, "NEW")  # the override copies, never mutates

    def test_order_cards_and_status_line(self):
        self.stamp("gain")
        eqs = list(self.eqs().values())  # gain HUMAN_VERIFIED, power NEW
        self.assertEqual([e.fn for e in E.order_cards(eqs)], ["power", "gain"])
        self.assertEqual(E.status_line(eqs), "1 of 2 checked; 1 to review; 0 FIX_FIRST")
        self.write(CALC, TOML)
        both = list(self.eqs().values())
        self.assertEqual([e.fn for e in E.order_cards(both)], ["gain", "power"])  # datasheet before derived

    def test_page_is_deterministic_and_write_page_writes_two_files(self):
        eqs = list(self.eqs(import_module=True).values())
        h, m = E.write_page(eqs, self.root / "out", "equations")
        self.assertEqual(sorted(p.name for p in (self.root / "out").iterdir()), ["equations.html", "equations.md"])
        self.assertEqual(h.read_text(encoding="utf-8"), E.page_html(eqs, "Equations review"))
        self.assertEqual(m.read_text(encoding="utf-8"), E.page_markdown(eqs, "Equations review"))

    def test_checked_equation_is_folded_and_listed_last(self):
        self.stamp("power")
        html = E.page_html(list(self.eqs(import_module=True).values()))
        self.assertIn("HUMAN_VERIFIED</summary>", html)
        self.assertLess(html.index("Gain of the fixture"), html.index("HUMAN_VERIFIED</summary>"))
        self.assertIn("1 of 2 checked", html)



TOOL = str(ROOT / "tools" / "equations.py")
EXTRA = '''

def volts(i, r):
    """Not a DS equation: Ohm's law for a sense voltage."""
    return i * r


def split(i, r):
    """Current and power in a resistor."""
    p = i * i * r
    v = i * r
    return p, v
'''


class Scaffold(Fixture):
    def setUp(self):
        super().setUp()
        self.write(CALC + EXTRA)

    def new(self, fn):
        return E.scaffold_into(self.dir, fn, E.load_folder(self.dir))

    def test_skeleton_shape_and_parse(self):
        text = E.scaffold_record(self.dir / "calc.py", "volts", E.load_folder(self.dir))
        rec = tomllib.loads(text)["equation"]["volts"]
        self.assertEqual((rec["title"], rec["cite"], rec["latex"]), ("TODO", "TODO", ["TODO"]))
        self.assertEqual(rec["kind"], "derived")  # the docstring starts "Not a DS equation"
        self.assertEqual(list(rec["symbols"]), ["i", "r", "result"])
        self.assertEqual(rec["symbols"]["i"], {"tex": "i", "meaning": "TODO", "unit": "TODO"})
        self.assertEqual(rec["reuse_search"].split(" -> ")[0], "find: volts sense voltage")
        self.assertTrue(rec["reuse_search"].endswith("-> none found"))
        found = tomllib.loads(E.scaffold_record(self.dir / "calc.py", "split", E.load_folder(self.dir)))["equation"]["split"]
        self.assertEqual(found["reuse_search"], "find: split current power resistor -> Fx.power, Fx.gain")  # ids come from `find`
        self.assertEqual(text, E.scaffold_record(self.dir / "calc.py", "volts", E.load_folder(self.dir)))  # deterministic

    def test_tuple_return_gets_quoted_result_keys_and_datasheet_kind(self):
        rec = tomllib.loads(E.scaffold_record(self.dir / "calc.py", "split"))["equation"]["split"]
        self.assertEqual(list(rec["symbols"]), ["i", "r", "result.p", "result.v"])
        self.assertEqual(rec["kind"], "TODO")  # never guessed as datasheet
        self.assertTrue(rec["reuse_search"].endswith("-> none found"))

    def test_tex_guess(self):
        self.assertEqual([E.tex_guess(n) for n in ("i", "t_c", "r0", "t_ref_c", "result")], ["i", "t_{c}", "r0", "t_{ref_c}", "result"])

    def test_new_appends_and_stub_is_fix_first_everywhere(self):
        self.new("volts")
        eq = self.eqs()["volts"]
        self.assertEqual(eq.state, "FIX_FIRST")
        self.assertTrue(any("TODO left in title" in m for m in eq.errors), eq.errors)
        self.assertTrue(any("TODO left in symbols.i.meaning" in m for m in eq.errors))
        self.assertTrue(any("TODO" in m for lvl, m in E.check_folder(self.dir)))
        self.assertIn("FIX_FIRST", E.stamp_refusal(eq, "alice", env={}))
        self.assertEqual(self.eqs()["power"].state, "NEW")  # the older records are untouched
        self.assertTrue((self.dir / "equations.toml").read_text(encoding="utf-8").startswith(TOML))

    def test_new_creates_the_file_with_its_header_and_refuses_repeats(self):
        (self.dir / "equations.toml").unlink()
        self.write(CALC + EXTRA + "\n\ndef _hidden(x):\n    return x\n")
        path = self.new("volts")
        text = path.read_text(encoding="utf-8")
        self.assertTrue(text.startswith(E.EQUATIONS_HEADER))
        self.assertEqual(sorted(E.read_records(path)), ["volts"])
        for fn, why in (("volts", "already exists"), ("_hidden", "private"), ("nope", "not found")):
            with self.assertRaises(E.EquationsError) as cm:
                E.scaffold_into(self.dir, fn)
            self.assertIn(why, str(cm.exception))

    def test_cli_new_then_lint_and_check_fail(self):
        r = subprocess.run([sys.executable, TOOL, "--root", str(self.root), "new", "Fx:volts"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("TODO field(s) to fill", r.stdout)
        for cmd in ("check", "lint"):
            r = subprocess.run([sys.executable, TOOL, "--root", str(self.root), cmd], capture_output=True, text=True)
            self.assertEqual(r.returncode, 1, cmd)
            self.assertTrue(r.stdout.startswith("FAIL"), r.stdout)
        r = subprocess.run([sys.executable, TOOL, "--root", str(self.root), "new", "Fx:nope"], capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 0)


class Lint(Fixture):
    def lint(self, fn):
        eqs = self.eqs()
        return E.lint_equation(eqs[fn], eqs and {e.id: e for e in eqs.values()})

    def rules(self, fn):
        return [x.split(": ")[1] for x in self.lint(fn)]

    def test_fixture_is_clean_and_line_shape(self):
        self.assertEqual(self.lint("power") + self.lint("gain"), [])
        self.edit("unit = \"W\"", "unit = \"furlong\"")
        self.assertEqual(self.lint("power"), ["Fx.power: unit: symbol result unit 'furlong' is not in the unit vocabulary "
                                              "(lib.equations.UNITS)"])

    def notes(self, fn):
        return E.lint_notes(self.eqs()[fn])

    def test_a_tex_findings_are_notes_not_errors(self):
        self.edit("R_G}", "R_X}")
        notes = self.notes("gain")
        self.assertTrue(any("tex-missing" in x and "'R_G'" in x for x in notes), notes)
        self.assertTrue(any("tex-uncovered" in x and "'R_X'" in x for x in notes), notes)
        self.assertEqual(self.lint("gain"), [])  # advisory: never blocks stamping
        self.assertIsNone(E.stamp_refusal(self.eqs()["gain"], "alice", env={}))
        self.assertEqual(E.check_findings(self.eqs().values()), [])
        self.assertTrue(E.check_notes(self.eqs().values()))
        self.write(CALC, TOML)
        self.edit("P = I^{2}\\,R", "P = \\gamma I^{2}\\,R")
        self.assertTrue(any("\\gamma" in x for x in self.notes("power")))
        self.write(CALC, TOML)
        self.edit("P = I^{2}\\,R", "P = \\min(I^{2}\\,R,\\ \\mathrm{kW})")  # allowed commands and unit text pass
        self.assertEqual(self.notes("power"), [])

    def test_normalization_makes_subscript_spellings_equal(self):
        self.assertEqual(len({E.normalize_tex(x) for x in (r"X_{abc}", r"X_\mathrm{abc}", r"X_abc", r"X_{\mathrm{abc}}")}), 1)
        self.assertEqual(E.normalize_tex(r"a\,\cdot\;b"), r"a \cdot b")
        calc = CALC.replace("def power(i, r):", "def power(i, r, tref=0):")
        for tex in (r"T_\mathrm{ref}", "T_{ref}", "T_ref"):
            toml = TOML.replace("'P = I^{2}\\,R'", "'P = I^{2}\\,R + T_{ref}'").replace(
                "[equation.power.symbols]", "[equation.power.symbols]\ntref = { tex = '" + tex + "', meaning = \"t\", unit = \"degC\" }")
            self.write(calc, toml)
            self.assertEqual(self.notes("power"), [], tex)

    def test_function_like_names_and_covered_subscripts_are_skipped(self):
        self.edit("P = I^{2}\\,R", "P = I^{2}\\,R_\\mathrm{WSK2512}(I)\\,R")
        self.assertEqual(self.notes("power"), [])  # an identifier followed by ( is a function name
        self.edit("R_\\mathrm{WSK2512}(I)", "R_\\mathrm{WSK2512}")
        self.assertEqual([x.split(": ")[2] for x in self.notes("power")], ["latex identifier 'R_WSK2512' is covered by no symbol tex, local or constant name"])  # one finding, not R, W, S, K

    def test_locals_silence_tex_uncovered_and_show_on_card_and_dossier(self):
        self.edit("P = I^{2}\\,R", "P = I^{2}\\,R + \\Delta_\\mathrm{x}")
        self.assertTrue(self.notes("power"))
        self.write(CALC, TOML.replace("P = I^{2}\\,R", "P = I^{2}\\,R + \\Delta_\\mathrm{x}").replace(
            "[equation.power.symbols]", "[equation.power.locals]\ndx = { tex = '\\Delta_{x}', meaning = \"local shift\" }\n\n[equation.power.symbols]"))
        self.assertEqual(self.notes("power"), [])
        eq = self.eqs()["power"]
        self.assertEqual(eq.errors, [])
        self.assertIn("local shift", E.card_html(eq))
        self.assertIn("local shift", E.dossier([eq]))
        self.assertIn("local shift", E.page_markdown([eq]))
        self.edit("meaning = \"local shift\"", "meaning = \"\"")
        self.assertTrue(any("locals.dx" in m for m in self.eqs()["power"].errors))

    def test_notes_are_shown_in_dossier_and_page(self):
        self.edit("R_G}", "R_X}")
        eq = self.eqs()["gain"]
        self.assertIn("Notes (advisory):\n- Fx.gain: tex-missing", E.dossier([eq]))
        self.assertIn("Notes (advisory)", E.card_html(eq))

    def test_cli_check_counts_notes_and_lint_lists_with_flag(self):
        self.edit("R_G}", "R_X}")
        r = subprocess.run([sys.executable, TOOL, "--root", str(self.root), "check"], capture_output=True, text=True)
        self.assertEqual((r.returncode, r.stdout.strip()), (0, "PASS equations: 0 of 2 checked (0 FIX_FIRST), 2 note(s)"))
        r = subprocess.run([sys.executable, TOOL, "--root", str(self.root), "lint", "--notes"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0)
        self.assertIn("0 findings, 2 note(s)", r.stdout)
        self.assertIn("NOTE Fx.gain: tex-missing", r.stdout)

    def test_parenthetical_unit_note_and_alternatives(self):
        for u, ok in (("ohm (function of degC)", True), ("1 or 1/degC", True), ("mV", True), ("list of (degC, 1)", True), ("furlong (x)", False)):
            self.assertEqual(E._units_ok(u), ok, u)
        self.edit('unit = "W"', 'unit = "W (peak)"')
        self.assertEqual(self.lint("power"), [])

    def test_b_units_checked_for_symbols_and_constants(self):
        self.write(CALC, TOML.replace("[equation.power.symbols]", '[equation.power.constants]\nk = { value = 3.0, unit = "stone", basis = "t" }\n\n[equation.power.symbols]'))
        self.assertTrue(any("constant k unit 'stone'" in x for x in self.lint("power")))
        self.assertEqual(E.lint_equation(self.eqs()["gain"]), [])  # V/V is in the vocabulary

    def test_c_literals_need_a_constant_or_unit_scale(self):
        self.edit("unit_scale = [49400.0]\n", "")
        self.assertEqual(self.lint("gain"), ["Fx.gain: literal: numeric literal 49400.0 (line 12) is neither in constants nor in unit_scale"])
        self.write(CALC, TOML.replace("unit_scale = [49400.0]\n", ""))
        self.edit("[equation.gain.symbols]", '[equation.gain.constants]\nrg0 = { value = 49400.0, unit = "ohm", basis = "DS p.20" }\n\n[equation.gain.symbols]')
        self.assertEqual(self.lint("gain"), [])
        self.write(CALC.replace("1 + 49.4e3", "1.0 + 0.0 + 0.5 + 2 + 49.4e3"), TOML)
        self.assertEqual(self.lint("gain"), [])  # 0, 1, 2, 0.5 and 1.0 need no declaration
        self.write(CALC.replace("return i * i * r", "return i * i * r + 3"), TOML)
        self.assertEqual(E.undeclared_literals(self.eqs()["power"]), ["3 (line 7)"])

    def test_c_bad_unit_scale_is_a_record_error(self):
        self.edit("unit_scale = [49400.0]", 'unit_scale = ["x"]')
        self.assertTrue(any("unit_scale must be" in m for m in self.eqs()["gain"].errors))

    def test_d_cite_shape(self):
        self.edit("DS p.20, Equation 1", "Equation 1")
        self.assertEqual(self.rules("gain"), ["cite-page"])
        self.write(CALC, TOML)
        self.edit("not a datasheet equation; physical relation", "physical relation")
        self.assertEqual(self.rules("power"), ["cite-derived"])
        eqs = self.eqs()
        self.assertEqual(len([x for x in E.check_findings(eqs.values()) if "derived cite" in x or "cite-derived" in x]), 1)  # no duplicate

    def test_e_extends_ids_exist(self):
        self.edit('cite = "not a datasheet equation; physical relation"', 'cite = "not a datasheet equation; physical relation"\nextends = "Fx.nope"')
        self.assertEqual(self.rules("power"), ["extends"])
        self.write(CALC, TOML)
        self.edit('cite = "not a datasheet equation; physical relation"', 'cite = "not a datasheet equation; physical relation"\nextends = "Fx.gain"')
        self.assertEqual(self.lint("power"), [])

    def test_f_todo_in_any_field(self):
        self.edit('title = "Power in a resistor"', 'title = "TODO"')
        self.assertEqual(self.lint("power"), ["Fx.power: todo: TODO left in title"])
        self.assertEqual(self.eqs()["power"].state, "FIX_FIRST")
        self.assertEqual(len([x for x in E.check_findings(self.eqs().values()) if "TODO" in x]), 1)  # reported once

    def test_cli_lint_and_check_pass_and_log(self):
        log = self.root / "lint.log"
        r = subprocess.run([sys.executable, TOOL, "--root", str(self.root), "lint", "Fx", "--log", str(log)], capture_output=True, text=True)
        self.assertEqual((r.returncode, r.stdout.strip()), (0, "PASS lint: 2 equation(s), 0 findings, 0 note(s)"), r.stdout)
        self.assertEqual(log.read_text(encoding="utf-8"), "")
        self.write(CALC, TOML.replace("unit_scale = [49400.0]\n", ""))
        r = subprocess.run([sys.executable, TOOL, "--root", str(self.root), "lint", "Fx:gain", "--log", str(log)], capture_output=True, text=True)
        self.assertEqual(r.returncode, 1)
        self.assertIn("literal", log.read_text(encoding="utf-8"))
        self.assertEqual(len(r.stdout.strip().splitlines()), 2)  # FAIL line plus the one finding

    def test_real_records_pass_lint(self):
        eqs = E.library_equations(ROOT)
        by_id = {e.id: e for e in eqs}
        self.assertEqual([x for e in eqs for x in E.lint_equation(e, by_id)], [])


class Dossier(Fixture):
    def test_deterministic_sorted_and_complete(self):
        a = E.dossier(list(self.eqs(import_module=True).values()))
        b = E.dossier(list(reversed(list(self.eqs(import_module=True).values()))))
        self.assertEqual(a.encode(), b.encode())
        self.assertLess(a.index("## Fx.gain"), a.index("## Fx.power"))
        for need in ("signature: `gain(rg)`", "- `G = 1 + \\dfrac", "| `rg` | `R_G` |", "```python", "  12      return 1 + 49.4e3 / rg",
                     "private helpers: none", "undeclared literals: none", "lint: none", "rg=5490", "9.998", "unit_scale: [49400.0]"):
            self.assertIn(need, a)
        self.assertNotIn("EXAMPLES", a.split("## Fx.power")[1])  # derived kind: no EXAMPLES
        self.assertNotRegex(a, r"20\d\d-\d\d-\d\d")  # no timestamps

    def test_private_helpers_callees_and_lint_are_listed(self):
        self.write(CALC.replace("return i * i * r", "return _sq(i) * r * 3").replace("def power", "def _sq(x):\n    return x * x\n\n\ndef power"))
        d = E.dossier(list(self.eqs().values()))
        self.assertIn("`_sq` (calc.py:4)", d)
        self.assertIn("   5      return x * x", d)
        self.assertIn("callees: `_sq`", d)
        self.assertIn("undeclared literals: 3 (line", d)
        self.assertIn("- Fx.power: literal:", d)

    def test_cli_dossier_out_file_is_identical_twice(self):
        outs = []
        for n in (1, 2):
            f = self.root / f"d{n}.md"
            r = subprocess.run([sys.executable, TOOL, "--root", str(self.root), "dossier", "Fx", "--out", str(f)], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            outs.append(f.read_bytes())
        self.assertEqual(outs[0], outs[1])
        self.assertIn("## Fx.power", outs[0].decode())


class Probe(Fixture):
    def test_matches_direct_call_and_checks_arguments(self):
        eq = self.eqs()["gain"]
        self.assertEqual(E.probe(eq, rg=5490.0), 1 + 49.4e3 / 5490.0)
        with self.assertRaises(E.EquationsError) as cm:
            E.probe(eq, rg=1.0, zz=2.0)
        self.assertIn("unknown zz", str(cm.exception))
        with self.assertRaises(E.EquationsError) as cm:
            E.probe(eq)
        self.assertIn("missing rg", str(cm.exception))

    def test_value_text_prints_tuples_in_full(self):
        self.assertEqual(E.value_text((1.5, 0.1 + 0.2, 3)), "(1.5, 0.30000000000000004, 3)")

    def test_parse_value(self):
        self.assertEqual([E.parse_value(x) for x in ("2", "1e-3", "hi", "True", "false", "None", "nan")][:6],
                         [2.0, 0.001, "hi", True, False, None])

    def test_cli_probe_accepts_strings_and_bools(self):
        self.write(CALC + "\n\ndef pick(side, on, x):\n    return (x if side == 'hi' else -x) if on else None\n")
        self.write(None, TOML + "\n[equation.pick]\ntitle='t'\n")  # record content is irrelevant to probe
        r = subprocess.run([sys.executable, TOOL, "--root", str(self.root), "probe", "Fx:pick", "side=hi", "on=true", "x=2"], capture_output=True, text=True)
        self.assertEqual((r.returncode, r.stdout.strip()), (0, "Fx.pick(side='hi', on=True, x=2.0) = 2.0"), r.stdout + r.stderr)

    def test_cli_probe(self):
        r = subprocess.run([sys.executable, TOOL, "--root", str(self.root), "probe", "Fx.power", "i=2", "r=0.5"], capture_output=True, text=True)
        self.assertEqual((r.returncode, r.stdout.strip()), (0, "Fx.power(i=2.0, r=0.5) = 2.0"), r.stdout + r.stderr)
        r = subprocess.run([sys.executable, TOOL, "--root", str(self.root), "probe", "Fx:power", "i=x", "r=1"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 1)  # a string is passed on; the function's own TypeError is reported
        self.assertIn("FAIL probe", r.stdout)
        r = subprocess.run([sys.executable, TOOL, "--root", str(self.root), "probe", "Fx:power", "i"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 2)


class PinGuard(Fixture):
    def flow(self, *versions):
        wf = self.root / ".github" / "workflows"
        wf.mkdir(parents=True, exist_ok=True)
        (wf / "ci.yml").write_text("jobs:\n  a:\n    steps:\n" + "".join(
            f"      - uses: actions/setup-python@v5\n        with:\n          python-version: {v}\n" for v in versions), encoding="utf-8")

    def test_matching_and_missing_workflows_pass(self):
        self.assertEqual(E.pin_matches_ci(self.root), [])
        self.flow('"3.12"', "'3.12.4'", "3.x")
        self.assertEqual(E.pin_matches_ci(self.root), [])

    def test_other_minor_is_a_finding_and_check_fails(self):
        self.flow('"3.12"', '"3.11"  # old')
        out = E.pin_matches_ci(self.root)
        self.assertEqual(len(out), 1)
        self.assertIn("ci.yml:9: python-version 3.11", out[0])
        self.assertIn("re-stamps every equation", out[0])
        r = subprocess.run([sys.executable, TOOL, "--root", str(self.root), "check"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 1)
        self.assertIn("change PINNED_PYTHON", r.stdout)

    def test_the_repo_ci_matches_the_pin(self):
        self.assertEqual(E.pin_matches_ci(ROOT), [])


class Index(unittest.TestCase):
    def test_generated_equations_index_is_in_sync(self):
        self.assertEqual((ROOT / "docs" / "EQUATIONS.md").read_text(encoding="utf-8"), readme.equations_index(ROOT))

    def test_index_is_in_top_files_and_lists_every_record(self):
        self.assertIn("docs/EQUATIONS.md", readme.TOP_FILES)
        text = readme.equations_index(ROOT)
        for e in E.library_equations(ROOT):
            self.assertIn(f"`{e.id}`", text)
        self.assertIn("do not edit", text)
        self.assertNotIn("NEW", text)  # no state column


if __name__ == "__main__":
    unittest.main()
