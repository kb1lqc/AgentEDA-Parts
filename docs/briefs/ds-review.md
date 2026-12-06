# Brief: datasheet review records (`tools/ds_review.py`; contract `docs/spec/review.md`)

- Trigger: `python3 tools/verify.py` runs it on changed parts (or their `review/<Mfr>/<Value>/`) and parts with no ledger.
  A new part comes from `python3 tools/scaffold.py <Mfr> <Value> --datasheet-url <vendor URL>`.
- Read `.review-cache/<Mfr>/<Value>/DELTA.md` first (human-stamped rows now STALE, with the TOML diff),
  then that folder's `README.md` (every row that is not HUMAN_VERIFIED). Committed: `review/<Mfr>/<Value>/review.toml` (`docs/spec/stamps.md`).
- Status (text layer, per run): AGREE_TEXT_CHECK, DISAGREE, UNSURE, NOT_FOUND. **AGREE_TEXT_CHECK is not verified.**
- State (ledger): HUMAN_VERIFIED, MACHINE_CHECKED (not human), STALE, NEW, UNVERIFIED, NOT_COVERED (PDF_CHANGED is retired: a PDF decides no state).
- STALE rows keep analysis labels below REVIEWED (`docs/spec/labels.md`). A person's stamp is their GitHub account + the row they saw.
- Agents never write or edit a stamp (`review/<Mfr>/<Value>/stamps/`, `machine.toml`); only a person does, with `tools/stamp.py <Value>:<key>`
  or `<Value>:pinout`, or the one-button `tools/review.py`, after the image (`params/<key>.md`, `evidence/pinout_p<n>.png`).
- Agents never edit `review/`; rerun the tool. Report the DELTA.md rows (key, state, status) to the human.
- A DISAGREE is a question for the page image, never a value to copy into the TOML.
- Optional local hook: `cp tools/pre-commit .git/hooks/pre-commit` (runs verify.py before each commit).
- Optional model second opinion: `docs/briefs/ds-review-model-prompt.md`; its output never changes data or states.
