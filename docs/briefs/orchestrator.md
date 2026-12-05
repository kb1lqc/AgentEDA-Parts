# Orchestrator procedure (component work)

Moved verbatim from `CLAUDE.md` (P3, kb1lqc/AgentEDA#5: CLAUDE.md is 40 lines or fewer). Load it when you run the
component procedure, brief a role, or report a part as done.

## Roles (give each agent its brief path, the datasheet path, a scratch dir, its writable files)
- Extractor (Haiku, one per part): `docs/briefs/extractor.md`.
- Verifier (fresh Haiku, read-only): `docs/briefs/verifier.md`.
- Wrapper (Haiku): `docs/briefs/wrapper.md`.
- Software engineer, Sonnet, only for `lib/` changes: `docs/briefs/sw-engineer.md`.
- Adversarial reviewer (Sonnet, read-only): `docs/briefs/adversarial-reviewer.md`.
- Schematic capture: `docs/briefs/schematic-capture.md`.
- Equations (author, verifier, reviewer, commands): `docs/briefs/equations.md`.
- At most two Sonnet agents at once.

## Component procedure (one Value per directory)
0. **Pre-flight.** Datasheet, datasheet URL (scaffold `--datasheet-url`), vendor files (symbol, footprint, STEP),
   `pdftoppm`, python3 3.11+ with matplotlib. Missing items I must supply: ONE message listing all with exact paths;
   continue without them, except a missing datasheet: stop. STEP missing: `step = "none"`, open item.
1. **Intake.** Revision, date, MPN decode, lifecycle as printed. Several packages, grades or options and none named:
   Stop. Same-package orderables: family dir (`docs/spec/family.md`); MLCC: `docs/spec/capacitor.md`; resistor
   series: `docs/spec/series.md`.
2. **KiCad files** (`docs/KICAD.md`); land rows, `[land]` map and footprint check: land brief (`docs/briefs/land.md`,
   `python3 -m lib.land <Value>`).
3. **Extract** `component.toml`, `calc.py` and `equations.toml` records (`equations.py find`, `new`, `lint`, `check`): extractor brief. Defaults table in `docs/spec/extract.md`.
4. **Zener wrapper**: wrapper brief and `zener-wrapper` skill.
5. **Verify**: verifier (equations: `equations.py dossier`, `probe`) and adversarial reviewer in parallel. Apply findings that cite the DS or the spec; log the
   rest as open items. A format change: spec first, then data, then `lib/` with tests. One targeted re-review.
6. **Generate** `python3 -m lib.readme`; re-run examples that use it. Catalog series (MLCC): with the manufacturer
   export in `docs/datasheets/`, run `python3 -m lib.catalog export-check <export.csv> <dir>` and commit
   `review/export_check.toml` (derived rows: a script proves them, no human tick).
7. **Report** (Done evidence below).

Apply the Defaults table instead of asking: Decision Log row, open item, continue.
**Stop and ask** only for: missing datasheet; unnamed package/grade/option choice; mirrored, rotated or mismatched
footprint; pin count or position conflict in the DS; missing NC/EP wording; two defaults that conflict; anything unsafe.
(Circuit design follows `ee-design` stop-and-ask.)

## Review: one goal
A person verifies only what a machine cannot. Classes: DERIVED (script re-proves it each verify, no stamp), HUMAN
(read from a PDF table, figure or equation, or used by a calc: one hash-bound tick), REFERENCE (display only).
Agent findings (verifier, adversarial) go to the PR description as applied or open items; nothing from them is committed.
Agents never stamp. Component PRs carry no stamps; the human check is its own `review/*` PR of stamps only
(`docs/spec/review.md`, `docs/spec/review-view.md`, `docs/reference.md`).

## Done: evidence to show
1. Pin table (number, name, type, function, cite); symbol match and format version.
2. Land pattern vs pads per dimension, courtyard, pin-1 marker, STEP status.
3. Param counts per kind; equations with cites; EXAMPLES results; `equations.py check` tail and lint findings.
4. Verifier and adversarial findings, applied or logged.
5. Verbatim tails of `lib.check`, `pcb build`, unittest.
6. README Zener checks table; `grep -rn 'waive_[a-z_0-9]*=' --include='*.zen' . | grep -v '/.pcb/'`.
7. Decision Log (default | case | open item); open items (DS ambiguities, 25 C-only and curve values,
   revision/PCN/lifecycle, lead finish, second sources, 3D-model pin-1 check).
8. `.review-cache/<Mfr>/<Value>/DELTA.md` rows listed for the human (key, state, status; `docs/briefs/ds-review.md`).

Modules: `ee-design`, `schematic-style`, `zener-wrapper` section 3. Examples: `docs/spec/lib-api.md`.

