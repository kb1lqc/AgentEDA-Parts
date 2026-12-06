# Stamp files (review state outside the `pcb` packages)

AgentEDA `docs/workspace.md` rules 1 to 6, decision T1. Code: `lib/stamps.py`, `tools/stamp.py`, `tools/migrate_stamps.py`,
`tools/check_stamps.py`. Tests: `tests/test_stamps.py`.

Review state is outside every `pcb` package, so a stamp changes no component and asks `pcb publish` for no tag: any file in
`components/<Mfr>/<Value>/` is package content (`pcb` 0.4.105 has no exclude option). Per part, `review/<Mfr>/<Value>/` holds:
- `review.toml` (the ledger: row hashes and cite pages, never a stamp or a state a stamp decides) and `export_check.toml`
  (above);
- `stamps/<login>.toml`, one file per person (the file name is their GitHub login): `[stamp."<key>"]` with exactly
  `hash` (the row's hash[:12]; the pins hash for `pinout`) and `date` (`YYYY-MM-DD`), keys sorted; and
  `[revoke."<key>"]` with exactly `target = "<login> <hash12>"` and `reason`. A person edits only their own file, so two
  people's stamp PRs never conflict. <key> is a `[param]` key, `pinout`, or `variant.<V>.<key>`;
- `machine.toml`: `[row."<key>"] verified = "<who> <YYYY-MM-DD> <method>"` and `hash` (the row's hash[:12] when the machine
  checked it) (sonnet-audit and other machine stamps; never `human:`, never a human check).

**A stamp changes only its stamp file.** No committed file holds anything a stamp decides: the ledger has no stamp,
stamp_hash or state (but REFERENCE and NOT_COVERED, which the component files decide), and `docs/PARTS.md` and the top
README carry no review status. So a stamp PR is the author's own stamp files and nothing else, two people stamping one
part never conflict, and CI may merge it (below). `lib.check` fails a stamp field or state left in the ledger.

Reading (`lib.stamps`, laid into the parsed TOML as `verified` by `lib.component.read_component`, `load`, `override_rows`):
per key, of the human stamps nobody revoked, one whose hash is the row's current hash (several people may stamp one
row; any one current stamp counts), else the latest (the ledger then says STALE), else the machine line. Logins compare
case-insensitively. A malformed entry or a revoke without a reason counts for nothing and fails lib.check.
States (`lib.stamps.ledger`, every reader of ledger states goes through it): the ledger's row hash against the chosen
stamp's pin (a human stamp's own hash12; a machine stamp's `hash`); HUMAN_VERIFIED, MACHINE_CHECKED or STALE as
docs/spec/review.md "Ledger state"; no stamp is NEW, every stamp revoked is UNVERIFIED.
A stamp counts once it is on `main` (rule 1): a label needs no tag. Part READMEs carry no review status or stamp
(`tools/status.py`, `docs/PARTS.md` and the review page show it).

Migration, once per repo: `python3 tools/migrate_stamps.py` (`--dry-run`) moves every inline `verified` line and the
in-package `review/` here and gives each machine stamp the `hash` its old ledger row pinned (`--pin-machine` runs only
that step), then `python3 tools/verify.py --regen --all` drops the stamp fields from the ledgers; `tests/test_stamps.py`
checks every stamp still counts and machine pins are kept, and `--snapshot FILE` records labels for a real repo. After it
the inline format is not read.

## Stamp source (T1 step 4)

Labels read human stamps from `main` (AgentEDA `docs/workspace.md` rule 8), rows from the checkout or pinned tag.
`lib.label` reads `$AGENTEDA_STAMPS_FROM`, a tree holding `review/<Mfr>/<Value>/stamps/` (a `git archive` of `main`;
`agenteda status` fetches and caches it), and `$AGENTEDA_STAMPS_SHA`, its commit; `--json` gives each label
`stamp_source = {from = "main" | "checkout", sha}`. A stamp counts only if its hash is the row's hash in the checkout, so
a stamp on `main` of a row the pinned tag holds differently is STALE there. Unset, or a path without `review/`: the
checkout's stamp files (a WARN when set). Opt-in (`lib.stamps.use_source`, for one `lib.label` run, restored after it): the stamp writer, the CI
checks and `lib.check` of the stamp files themselves read the checkout. `machine.toml` stays with the part's content.

A `pcb` cache copy of a tagged part (`<...>/components/<Mfr>/<Value>/<X.Y.Z>/` with its `component.toml`, AgentEDA
`docs/workspace.md` rule 7) has no `review/` beside it. `lib.stamps.pcb_cached` recognises it; its review dir is
`review/<Mfr>/<Value>/` (version dropped), and its stamp files and `machine.toml` are read from the `use_source` tree.
Without a source it reads none, so a caller that loads parts from the cache sets one first.

## Auto-merge (T1 step 2)
`tools/automerge.py` gives the verdict and `.github/workflows/automerge.yml` acts on it. The workflow runs on
`workflow_run` after `verify` passes on a PR, or after an approving review (`review-approved.yml`). It runs main's copy
of the tool on the PR head, never the PR's copy. It skips forks, drafts and a head that has moved since the run.
- **stamp-only**: every changed file is the author's own `review/<Mfr>/<Value>/stamps/<login>.toml`, and none is
  deleted. Each change must be append-only and hash-matched:
  - a new `[stamp]` whose hash is the row's hash on main's ledger;
  - a changed `[stamp]` only when its old hash no longer matches main (refreshing one's own stale stamp);
  - a new `[revoke]` naming a stamp that is on main (anyone may revoke; it needs no approval);
  - no entry removed and no revoke changed.
  It merges. Any other file in the PR (even a generated one) makes it manual.
- **part**: only `components/<Mfr>/<Value>/**` (no component.toml deleted), the review dir's `review.toml`,
  `export_check.toml` and `machine.toml`, `docs/PARTS.md`, `docs/EQUATIONS.md`, and `README.md` inside its generated
  block. It merges, unless it lapses a stamp. A lapse is a row or pinout HUMAN_VERIFIED on main (main's ledger and stamp files) that the
  head's ledger hashes differently or drops. Then CI posts the `<!-- lapsed-stamps -->` comment (lapsed keys, the
  `.github/CODEOWNERS` owners, the review command). The PR merges after one approval of the head commit from someone
  other than the author.
- **manual**: anything else, including stamps mixed with other changes. A person merges.
A reviewer's open "changes requested" blocks every auto-merge.
The merge is `gh pr merge --merge --match-head-commit <sha>` with the workflow token. A merge by that token starts no
push workflow, so the workflow then starts `verify` on main, and `release` for a part PR, by `workflow_dispatch` (the
one event the token may start; no App or PAT secret). `tools/check_stamps.py` still fails
any PR that changes someone else's stamp file.
