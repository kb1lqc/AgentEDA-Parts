# Stamp files (review state outside the `pcb` packages)

AgentEDA `docs/workspace.md` rules 1 to 6, decision T1. Code: `lib/stamps.py`, `tools/stamp.py`, `tools/migrate_stamps.py`,
`tools/check_stamps.py`. Tests: `tests/test_stamps.py`.

Review state is outside every `pcb` package, so a stamp changes no component and asks `pcb publish` for no tag: any file in
`components/<Mfr>/<Value>/` is package content (`pcb` 0.4.105 has no exclude option). Per part, `review/<Mfr>/<Value>/` holds:
- `review.toml` (the ledger) and `export_check.toml` (above);
- `stamps/<login>.toml`, one file per person (the file name is their GitHub login): `[stamp."<key>"]` with exactly
  `hash` (the row's hash[:12]; the pins hash for `pinout`) and `date` (`YYYY-MM-DD`), keys sorted; and
  `[revoke."<key>"]` with exactly `target = "<login> <hash12>"` and `reason`. A person edits only their own file, so two
  people's stamp PRs never conflict. <key> is a `[param]` key, `pinout`, or `variant.<V>.<key>`;
- `machine.toml`: `[row."<key>"] verified = "<who> <YYYY-MM-DD> <method>"` (sonnet-audit and other machine stamps; never
  `human:`, never a human check).

Reading (`lib.stamps`, laid into the parsed TOML as `verified` by `lib.component.read_component`, `load`, `override_rows`):
per key, of the human stamps nobody revoked, one whose hash is the row's current hash (several people may stamp one
row; any one current stamp counts), else the latest (the ledger then says STALE), else the machine line. Logins compare
case-insensitively. A malformed entry or a revoke without a reason counts for nothing and fails lib.check. Backfill
(no ledger yet) pins a stamp to the row at the commit that added its entry (git blame of the stamp file).
A stamp counts once it is on `main` (rule 1): a label needs no tag. Part READMEs carry no review status or stamp
(`tools/status.py`, `docs/PARTS.md` and the review page show it).

Migration, once per repo: `python3 tools/migrate_stamps.py` (`--dry-run`) moves every inline `verified` line and the
in-package `review/` here, then `python3 tools/verify.py --regen --all`; `tests/test_stamps.py` shows every label and count
is the same before and after, and `--snapshot FILE` records them for a real repo. After it the inline format is not read.
Planned (T1 step 2): stamp-only PRs auto-merge when CI proves own file, append-only and hash match.
