"""lib.stamps and tools/migrate_stamps.py: review state outside the `pcb` packages (docs/spec/stamps.md)."""
import json
import os
import sys
import tomllib
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "tests" / "fixtures"))
sys.path.insert(0, str(ROOT))
import migrate_stamps as M  # noqa: E402
import stampfix as SF  # noqa: E402
from lib import label, review_status, stamps  # noqa: E402
from lib.component import pinout_hash, read_component, row_hash  # noqa: E402
from test_ds_review import BODY, COMP, HEAD, PINS, Base, prow  # noqa: E402

H = "0123456789ab"


def legacy_reads():
    """lib as it read stamps before T1: the `verified` lines of component.toml and variants.toml, no stamp files."""
    return mock.patch.object(stamps, "apply", lambda folder, data, variants=None: (data, variants))


class Part(Base):
    @property
    def d(self):
        return self.root / COMP

    def file(self, who):
        return self.root / "review/Acme/X/stamps" / f"{who}.toml"


class Lines(Part):
    def test_current_stamp_wins_then_latest_then_machine(self):
        cur = row_hash(tomllib.loads((self.d / "component.toml").read_text())["param"]["iq"])[:12]
        SF.raw_entry(self.d, "alice", f'[stamp."iq"]\nhash = "{cur}"\ndate = "2026-11-01"\n')
        SF.raw_entry(self.d, "bob", f'[stamp."iq"]\nhash = "{H}"\ndate = "2026-12-01"\n')
        got = stamps.lines(self.d, {"iq": cur})
        self.assertEqual(got["iq"], f"human:alice 2026-11-01 row {cur}")  # the current one, though older
        self.assertEqual(stamps.lines(self.d)["iq"], f"human:bob 2026-12-01 row {H}")  # no current hash: the latest
        self.assertEqual(stamps.lines(self.d)["vos"], "tester 2026-11-20 page-image ds_review abc")  # machine.toml

    def test_human_outranks_machine_and_revoke_drops_one(self):
        SF.raw_entry(self.d, "alice", f'[stamp."vos"]\nhash = "{H}"\ndate = "2026-11-01"\n')
        self.assertTrue(stamps.lines(self.d)["vos"].startswith("human:alice"))
        SF.raw_entry(self.d, "carol", f'[revoke."vos"]\ntarget = "alice {H}"\nreason = "wrong row"\n')
        self.assertEqual(stamps.lines(self.d)["vos"], "tester 2026-11-20 page-image ds_review abc")
        self.assertEqual(stamps.who_stamped(self.d)["vos"], [("alice", "2026-11-01", H, True)])

    def test_apply_ignores_a_leftover_inline_line(self):
        data = {"param": {"iq": {"typ": 1, "verified": "human:mallory 2026-11-01 row " + H}}}
        stamps.apply(self.d, data)
        self.assertNotIn("verified", data["param"]["iq"])  # only the stamp files count

    def errors(self, known=None):
        return [m for lvl, m in stamps.problems(self.d, known) if lvl == "ERROR"]

    def test_clean_part_has_none(self):
        self.run_r()
        self.assertEqual(stamps.problems(self.d, {"vos", "iq"}), [])

    def test_bad_files_and_entries(self):
        SF.raw_entry(self.d, "bad_login", "")
        SF.raw_entry(self.d, "alice", "[stamp.iq\n")
        SF.raw_entry(self.d, "bob", f'[note]\nx = 1\n[stamp."iq"]\nhash = "{H}"\n[revoke."iq"]\ntarget = "alice"\nreason = "r"\n')
        errs = "\n".join(self.errors())
        self.assertIn("stamps/bad_login.toml: the file name must be a GitHub login", errs)
        self.assertIn("stamps/alice.toml: not valid TOML", errs)
        self.assertIn("stamps/bob.toml: unknown table [note]", errs)
        self.assertIn("stamps/bob.toml [stamp.iq]: needs exactly", errs)
        self.assertIn("stamps/bob.toml [revoke.iq]: needs exactly", errs)

    def test_unknown_row_is_a_warning(self):
        SF.raw_entry(self.d, "alice", f'[stamp."gone"]\nhash = "{H}"\ndate = "2026-11-01"\n')
        warns = [m for lvl, m in stamps.problems(self.d, {"iq", "vos"}) if lvl == "WARN"]
        self.assertTrue(any("[stamp.gone]: no such row" in m for m in warns), warns)

    def test_stray_file_and_legacy_dir(self):
        rdir = self.root / "review/Acme/X"
        (rdir / "notes.md").write_text("x")
        (rdir / "stamps" / "deep").mkdir(parents=True)
        (rdir / "stamps" / "deep" / "a.toml").write_text("")
        (self.d / "review").mkdir()
        (self.d / "review" / "review.toml").write_text("")
        errs = "\n".join(self.errors())
        self.assertIn("review/Acme/X/notes.md: only review.toml", errs)
        self.assertIn("review/Acme/X/stamps/deep/a.toml: only review.toml", errs)
        self.assertIn("review/ inside the package", errs)


class StampSource(Part):
    """Rule 8 of AgentEDA docs/workspace.md: labels read human stamps from a `main` tree, rows from the checkout."""

    def setUp(self):
        super().setUp()
        self.main = self.root / "main-tree"
        self.cur = row_hash(tomllib.loads((self.d / "component.toml").read_text())["param"]["iq"])[:12]
        self.addCleanup(stamps.use_source, "", "")  # back to the checkout for the next test

    def on_main(self, login, text):
        f = self.main / "review/Acme/X/stamps" / f"{login}.toml"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text)

    def test_main_stamps_count_checkout_ones_do_not(self):
        self.on_main("alice", f'[stamp."iq"]\nhash = "{self.cur}"\ndate = "2026-11-01"\n')
        SF.raw_entry(self.d, "bob", f'[stamp."iq"]\nhash = "{self.cur}"\ndate = "2026-12-01"\n')  # not merged yet
        self.assertEqual(stamps.use_source(self.main, "abc123"), {"from": "main", "sha": "abc123"})
        self.assertEqual(stamps.lines(self.d, {"iq": self.cur})["iq"], f"human:alice 2026-11-01 row {self.cur}")
        self.assertEqual([f.stem for f in stamps.stamp_files(self.d, own=True)], ["bob"])  # lib.check: the checkout
        stamps.use_source("", "")
        self.assertEqual(stamps.source(), {"from": "checkout", "sha": ""})
        self.assertTrue(stamps.lines(self.d, {"iq": self.cur})["iq"].startswith("human:bob"))

    def test_other_hash_is_not_current_and_a_revoke_on_main_drops_it(self):
        self.on_main("alice", f'[stamp."iq"]\nhash = "{H}"\ndate = "2026-11-01"\n')
        stamps.use_source(self.main)
        self.assertEqual(stamps.lines(self.d, {"iq": self.cur})["iq"], f"human:alice 2026-11-01 row {H}")  # STALE pin
        self.on_main("carol", f'[revoke."iq"]\ntarget = "alice {H}"\nreason = "wrong row"\n')
        self.assertNotIn("iq", stamps.lines(self.d, {"iq": self.cur}))

    def test_pcb_cache_copy_reads_the_source_tree(self):
        """A `pcb` cache copy (components/<Mfr>/<Value>/<X.Y.Z>/) has no review/ beside it: stamps and machine stamps
        come from the source tree at review/<Mfr>/<Value>/, never review/<Mfr>/<Value>/<X.Y.Z>/."""
        import shutil
        cache = self.root / "pcb-cache/AgentEDA-Parts/components/Acme/X/0.9.0"
        shutil.copytree(self.d, cache)
        self.assertTrue(stamps.pcb_cached(cache))
        self.assertFalse(stamps.pcb_cached(self.d))
        self.assertEqual(stamps.review_dir(cache), self.root / "pcb-cache/AgentEDA-Parts/review/Acme/X")
        self.on_main("alice", f'[stamp."iq"]\nhash = "{self.cur}"\ndate = "2026-11-01"\n')
        shutil.copy(self.root / "review/Acme/X/machine.toml", self.main / "review/Acme/X/machine.toml")
        self.assertEqual(stamps.lines(cache, {"iq": self.cur}), {})  # no source: nothing beside the cache
        stamps.use_source(self.main, "abc123")
        got = stamps.lines(cache, {"iq": self.cur})
        self.assertEqual(got["iq"], f"human:alice 2026-11-01 row {self.cur}")
        self.assertEqual(got["vos"], "tester 2026-11-20 page-image ds_review abc")  # machine.toml from the source
        self.run_r()  # the ledger (review.toml), copied to the source tree: a cache copy's ledger() reads it there
        shutil.copy(self.root / "review/Acme/X/review.toml", self.main / "review/Acme/X/review.toml")
        self.assertEqual(stamps.ledger(cache).get("row", {}).keys(), stamps.ledger(self.d).get("row", {}).keys())
        self.assertTrue(stamps.ledger(cache).get("row"))
        self.assertEqual(stamps.source_file(cache, stamps.EXPORT), self.main / "review/Acme/X" / stamps.EXPORT)

    def test_env_and_missing_tree(self):
        self.on_main("alice", "")
        with mock.patch.dict(os.environ, {stamps.ENV: str(self.main), stamps.ENV_SHA: "f00"}):
            self.assertEqual(stamps.use_source(), {"from": "main", "sha": "f00"})
        with mock.patch.dict(os.environ, {stamps.ENV: str(self.root / "nowhere")}):
            self.assertEqual(stamps.use_source()["from"], "checkout")

    def test_label_json_carries_the_source(self):
        self.on_main("alice", f'[stamp."iq"]\nhash = "{self.cur}"\ndate = "2026-11-01"\n')
        out = []
        with mock.patch.dict(os.environ, {stamps.ENV: str(self.main), stamps.ENV_SHA: "f00"}), \
                mock.patch("builtins.print", lambda *a, **k: out.append(a[0] if a else "")):
            label.main(["--all", "--json"], root=self.root)
        self.assertEqual(json.loads(out[0])[0]["stamp_source"], {"from": "main", "sha": "f00"})
        self.assertEqual(stamps.source(), {"from": "checkout", "sha": ""})  # nothing leaks past main()


class Migration(Part):
    def make(self, body=None, pdf=None):  # a pre-T1 part: inline stamps, ledger inside the package
        body = BODY + PINS if body is None else body
        super().make(body, pdf)  # Base.make relocates; undo it to start from the legacy layout
        for f in self.root.glob("review/Acme/X/*.toml"):
            f.unlink()

    def legacy(self, vos_pin=None):
        """Write the inline stamps (machine on vos, human on iq and the pinout) and the ledger in the package, its
        [row.vos] pinning the machine stamp at vos_pin (default: the row as it is) as the pre-T1 ledger did."""
        t = (self.d / "component.toml").read_text()
        data = tomllib.loads(t)
        iq = row_hash(data["param"]["iq"])[:12]
        pins = pinout_hash(data["pin"])[:12]
        t = t.replace('typ = 10\nmax = 35\n', 'typ = 10\nmax = 35\nverified = "tester 2026-11-20 page-image ds_review abc"\n', 1)
        t = t.replace('typ = 1.2\nmax = 2\n', f'typ = 1.2\nmax = 2\nverified = "human:alice 2026-11-20 page-image ds_review '
                                              f'{"f" * 12} row {iq}"  {stamps.MARK}\n', 1)
        t += f'\n[pinout]\nverified = "human:bob 2026-11-21 pins {pins}"\n'
        (self.d / "component.toml").write_text(t)
        with legacy_reads():
            self.assertEqual(self.run_r()[0], 0)
            before = self.snapshot()
        led = self.root / "review/Acme/X/review.toml"
        (self.d / "review").mkdir()
        vos = row_hash(tomllib.loads(t)["param"]["vos"])
        text = led.read_text().replace("[row.vos]\n", f'[row.vos]\nstamp_hash = "{vos_pin or vos}"\n')
        (self.d / "review" / "review.toml").write_text(text)
        led.unlink()
        return before

    def snapshot(self):
        lab = label.part_label(self.d, self.root, gates=False)
        r = review_status.review(self.d, self.root, local_pdf=False)
        return json.dumps({"maturity": lab["maturity"], "counts": lab["counts"], "k": r["k"], "n": r["n"],
                           "checked": review_status.checked_rows(self.d, local_pdf=False)}, sort_keys=True)

    def test_every_stamp_counts_after_and_machine_pins_are_kept(self):
        """The stamps the inline lines held count after the migration (the real repo's before/after label snapshot is
        the PR's evidence), and a machine stamp keeps the row hash the old ledger pinned, not the row as it is now."""
        for pin, vos in ((None, "MACHINE_CHECKED"), ("0" * 64, "STALE")):
            with self.subTest(pin=pin):
                self.make()
                self.legacy(vos_pin=pin)
                rc, out = M.migrate(self.root)
                self.assertEqual(rc, 0, out)
                self.assertEqual(self.run_r()[0], 0)
                self.assertEqual(review_status.checked_rows(self.d, local_pdf=False),
                                 {"iq": ("alice", "2026-11-20"), "pinout": ("bob", "2026-11-21")})
                self.assertEqual(stamps.ledger(self.d)["row"]["vos"]["state"], vos)

    def test_moves_and_strips_exactly(self):
        self.legacy()
        old = tomllib.loads((self.d / "component.toml").read_text())
        rc, out = M.migrate(self.root)
        self.assertEqual(rc, 0, out)
        self.assertIn("moved: 2 human stamp(s), 1 machine stamp(s), 1 review record(s)", "\n".join(out))
        self.assertEqual(out[-1], "next: python3 tools/verify.py --regen --all")
        new = tomllib.loads((self.d / "component.toml").read_text())
        self.assertNotIn("pinout", new)  # the [pinout] table held only the stamp
        self.assertEqual(new, M._no_verified({k: v for k, v in old.items() if k != "pinout"}))
        self.assertFalse((self.d / "review").exists())
        rdir = self.root / "review/Acme/X"
        self.assertTrue((rdir / "review.toml").is_file())
        alice = (rdir / "stamps/alice.toml").read_text()
        self.assertIn('[stamp."iq"]  ' + stamps.MARK, alice)  # the Claude Code approval mark is kept
        self.assertEqual(tomllib.loads(alice)["stamp"]["iq"]["date"], "2026-11-20")
        self.assertEqual(sorted(tomllib.loads((rdir / "stamps/bob.toml").read_text())["stamp"]), ["pinout"])
        self.assertEqual(tomllib.loads((rdir / "machine.toml").read_text())["row"]["vos"]["verified"],
                         "tester 2026-11-20 page-image ds_review abc")
        self.assertTrue(read_component(self.d)["param"]["iq"]["verified"].startswith("human:alice 2026-11-20 row "))
        again = M.migrate(self.root)[1]  # a second run: nothing
        self.assertIn("moved: 0 human stamp(s), 0 machine stamp(s), 0 review record(s)", again)
        self.assertIn("pinned machine stamps in 0 part(s) (0 entries)", again)

    def test_malformed_human_stamp_refuses_everything(self):
        t = (self.d / "component.toml").read_text()
        (self.d / "component.toml").write_text(t.replace("typ = 1.2\n", 'typ = 1.2\nverified = "human:alice looked"\n', 1))
        before = (self.d / "component.toml").read_text()
        rc, out = M.migrate(self.root)
        self.assertEqual(rc, 1)
        self.assertIn("malformed human stamp", out[0])
        self.assertEqual((self.d / "component.toml").read_text(), before)
        self.assertFalse((self.root / "review/Acme/X/stamps").exists())

    def test_dry_run_writes_nothing(self):
        self.legacy()
        before = (self.d / "component.toml").read_text()
        rc, out = M.migrate(self.root, dry_run=True)
        self.assertEqual(rc, 0)
        self.assertTrue(out[-1].startswith("would move: 2 human"))
        self.assertEqual((self.d / "component.toml").read_text(), before)


if __name__ == "__main__":
    unittest.main()
