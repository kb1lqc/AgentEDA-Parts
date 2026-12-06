"""tools/automerge.py: which PRs CI may merge by itself (stamp-only, part, lapse exception) on real git repos."""
import contextlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import automerge as A  # noqa: E402

G = ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false"]
HA, HB, HP = "a" * 64, "b" * 64, "c" * 64
COMP = "components/Acme/X/component.toml"
LEDGER = "review/Acme/X/review.toml"
BOB, ALICE = "review/Acme/X/stamps/bob.toml", "review/Acme/X/stamps/alice.toml"
README = "# Lib\n\n<!-- review-status:start -->\nold\n<!-- review-status:end -->\n\nProse.\n"


def ledger(ha=HA, hb=HB, a_state="HUMAN_VERIFIED"):
    return (f'[pinout]\nstate = "HUMAN_VERIFIED"\nhash = "{HP}"\n\n[row.a]\nstate = "{a_state}"\nhash = "{ha}"\n\n'
            f'[row.b]\nstate = "NEW"\nhash = "{hb}"\n')


def stamp(key, h, date="2026-12-01"):
    return f'[stamp."{key}"]\nhash = "{h}"\ndate = "{date}"\n'


MAIN = {COMP: '[param.a]\nvalue = 1\n', LEDGER: ledger(), BOB: stamp("a", HA[:12]) + stamp("pinout", HP[:12]),
        "README.md": README, "tools/x.py": "x = 1\n", ".github/CODEOWNERS": "* @lead\ncomponents/Acme/ @acme-team\n"}


class Repo(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.r = Path(self._t.name)
        subprocess.run(G + ["init", "-q", "-b", "main"], cwd=self.r, check=True)
        self.commit(MAIN)
        subprocess.run(G + ["checkout", "-q", "-b", "pr"], cwd=self.r, check=True)

    def tearDown(self):
        self._t.cleanup()

    def commit(self, files, rm=()):
        for p in rm:
            subprocess.run(G + ["rm", "-q", p], cwd=self.r, check=True)
        for p, t in files.items():
            f = self.r / p
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(t, encoding="utf-8")
        subprocess.run(G + ["add", "-A"], cwd=self.r, check=True)
        subprocess.run(G + ["commit", "-qm", "c", "--allow-empty"], cwd=self.r, check=True)

    def verdict(self, files, rm=(), author="alice", approvals="", comment=False):
        self.commit(files, rm)
        buf = io.StringIO()
        args = ["--root", str(self.r), "--main", "main", "--head", "pr", "--author", author, "--approvals", approvals]
        with contextlib.redirect_stdout(buf):
            rc = A.main(args + (["--comment"] if comment else []))
        self.assertEqual(rc, 0)
        return buf.getvalue() if comment else json.loads(buf.getvalue())

    def assertVerdict(self, v, cls, merge):
        self.assertEqual((v["class"], v["merge"]), (cls, merge), v["reasons"])


class StampOnly(Repo):
    def test_new_own_stamp_matching_main_merges(self):
        self.assertVerdict(self.verdict({ALICE: stamp("a", HA[:12])}), "stamp-only", True)

    def test_login_case_and_bob_adds_to_his_file(self):
        self.assertVerdict(self.verdict({BOB: MAIN[BOB] + stamp("b", HB[:12])}, author="Bob"), "stamp-only", True)

    def test_hash_not_mains_row(self):
        v = self.verdict({ALICE: stamp("b", "0" * 12)})
        self.assertVerdict(v, "stamp-only", False)
        self.assertIn("is not main's row hash", v["reasons"][0])

    def test_unknown_row(self):
        self.assertIn("no such row", self.verdict({ALICE: stamp("zz", HA[:12])})["reasons"][0])

    def test_someone_elses_file(self):
        v = self.verdict({BOB: MAIN[BOB] + stamp("b", HB[:12])})
        self.assertVerdict(v, "stamp-only", False)
        self.assertIn("not the author's", v["reasons"][0])

    def test_removing_an_entry_is_not_append_only(self):
        v = self.verdict({BOB: stamp("a", HA[:12])}, author="bob")
        self.assertIn("removed (append-only)", v["reasons"][0])

    def test_deleting_the_file(self):
        self.assertIn("deleted", self.verdict({}, rm=[BOB], author="bob")["reasons"][0])

    def test_changing_a_current_stamp(self):
        v = self.verdict({BOB: stamp("a", HA[:12], "2026-12-05") + stamp("pinout", HP[:12])}, author="bob")
        self.assertIn("changes a current stamp", v["reasons"][0])

    def test_refreshing_own_stale_stamp_merges(self):
        subprocess.run(G + ["checkout", "-q", "main"], cwd=self.r, check=True)
        self.commit({LEDGER: ledger(ha="d" * 64, a_state="STALE")})  # row a changed on main; bob's stamp is stale
        subprocess.run(G + ["checkout", "-q", "-B", "pr"], cwd=self.r, check=True)
        v = self.verdict({BOB: stamp("a", "d" * 12, "2026-12-06") + stamp("pinout", HP[:12])}, author="bob")
        self.assertVerdict(v, "stamp-only", True)

    def test_revoke_of_a_stamp_on_main_merges(self):
        rev = '[revoke."a"]\ntarget = "bob ' + HA[:12] + '"\nreason = "misread the table"\n'
        self.assertVerdict(self.verdict({ALICE: rev}), "stamp-only", True)

    def test_revoke_without_reason_or_of_nothing(self):
        bad = '[revoke."a"]\ntarget = "bob ' + "0" * 12 + '"\nreason = "x"\n'
        self.assertIn("has no stamp", self.verdict({ALICE: bad})["reasons"][0])

    def test_mixed_with_a_part_change_is_manual(self):
        v = self.verdict({ALICE: stamp("b", HB[:12]), COMP: '[param.a]\nvalue = 2\n'})
        self.assertVerdict(v, "manual", False)

    def test_mixed_with_a_generated_file_is_manual(self):
        self.assertVerdict(self.verdict({ALICE: stamp("b", HB[:12]), "docs/PARTS.md": "x\n"}), "manual", False)

    def test_non_table_entries_are_a_finding_not_a_crash(self):
        self.assertIn("is not a table", self.verdict({ALICE: "stamp = 5\n"})["reasons"][0])


class Part(Repo):
    def test_new_row_without_lapse_merges(self):
        v = self.verdict({COMP: '[param.a]\nvalue = 1\n[param.c]\nvalue = 3\n', LEDGER: ledger() + '\n[row.c]\nstate = '
                          '"NEW"\nhash = "' + "e" * 64 + '"\n', "docs/PARTS.md": "x\n",
                          "README.md": README.replace("old", "new")})
        self.assertVerdict(v, "part", True)
        self.assertEqual(self.verdict({}, comment=True), "")

    def test_new_part_merges(self):
        self.assertVerdict(self.verdict({"components/Acme/Y/component.toml": "[part]\n",
                                         "review/Acme/Y/review.toml": "[inputs]\n"}), "part", True)

    def test_lapse_needs_another_engineers_approval(self):
        files = {COMP: '[param.a]\nvalue = 2\n', LEDGER: ledger(ha="f" * 64, a_state="STALE")}
        v = self.verdict(files)
        self.assertVerdict(v, "part", False)
        self.assertEqual((v["lapsed"], v["needs_approval"]), ({"Acme/X": ["a"]}, True))
        self.assertVerdict(self.verdict({}, approvals="alice"), "part", False)  # the author's own does not count
        self.assertVerdict(self.verdict({}, approvals="alice,carol"), "part", True)
        c = self.verdict({}, comment=True)
        self.assertTrue(c.startswith(A.MARKER))
        self.assertIn("- X: `a` (owners: @acme-team)", c)
        self.assertIn("agenteda review show X", c)

    def test_outside_paths_are_manual(self):
        for files, rm, want in (({"tools/x.py": "x = 2\n"}, (), "outside the auto-merge paths"),
                                ({"README.md": README + "More.\n"}, (), "README.md: outside"),
                                ({}, [COMP], "deletes a component"),
                                ({"review/Acme/X/notes.txt": "x"}, (), "outside")):
            with self.subTest(want=want):
                self.tearDown()
                self.setUp()
                v = self.verdict(files, rm)
                self.assertVerdict(v, "manual", False)
                self.assertIn(want, v["reasons"][0])

    def test_nothing_changed(self):
        self.assertVerdict(self.verdict({}), "manual", False)


if __name__ == "__main__":
    unittest.main()
