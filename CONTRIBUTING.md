# Contributing to the component library

Everything happens in Claude Code with the AgentEDA plugin ([README](README.md#start)), in your `AgentEDA-Parts-dev`
clone. A wrong number here reaches every design that uses the part, so every number has a page cite and a person checks
every row that matters against the page image.

## Add a part

1. Say "new branch for <part>", then drop the datasheet PDF into the prompt (or paste its URL) and say "add this part".
   Drop the maker's KiCad download in too, if you have it.
2. Confirm the maker and part number the agent reads back. If the datasheet covers several packages or grades, say
   which one you need.
3. The agent imports it as DRAFT and fills the rows your design needs, each from the page image with its cite. It never
   types a number from memory, and it asks you before using a part you did not name.
4. "Run the gates", then "open the PR". The PR holds the part with no stamps; a bot comment counts the rows still to
   check.

## Check the numbers (the human part)

Agents find defects before the PR; that never counts as a check. A row counts only when a person has compared it with
the datasheet page:

1. "Which rows of INA229AIDGS still need a person?", or "show the rows INA229HighSideMonitor reads".
2. "Show me INA229AIDGS:vs_abs": the row beside its datasheet crop. Compare value and sign, unit, the min, typ and max
   columns, conditions, footnotes, and the cite. Reply `ok`, or say what is wrong (a wrong row becomes a fix, never a
   stamp; an unclear one becomes an issue).
3. "Stamp the ok rows": one stamp command appears at the permission prompt. Approve it only if it lists exactly the rows
   you confirmed. Your approval is the stamp: your GitHub login, the day and the row's hash.
4. "Open the stamp PR". It holds only stamps. CI fails it if a new stamp names anyone but the PR author.

Formulas work the same way: "review the WSK2512 formulas", reply `ok` per card, then "stamp the ok formulas".

## Release

Type `/agenteda:release parts <version>`. You see the plan first (the tags it would create), then approve the release
at the permission prompt. Then, in AgentEDA-Blocks, say "bump Parts to <version>".

How it all works underneath: [docs/reference.md](docs/reference.md).

## Glossary

| Term | Meaning |
|---|---|
| rows that matter | Rows a person must tick: absolute maximums, package dimension and land rows (not assembly-test, mass or weight rows), junction-to-case and maximum junction temperature, every value a calculation uses (including a catalog series' temperature-coefficient rows), and the pinout. Rule: `docs/spec/review-view.md`. |
| derived | A value a script proves on every verify (catalog rows against the manufacturer export). Needs no tick. |
| used value not covered | A value the library uses that the review record does not cover yet (a catalog or variant key). It is not counted in k or n. |
| stamp (verified line) | The `verified = "human:<login> ..."` line a person writes after ticking a row against the page image. |
| checked, needs check, reference | Row states on the review page. |
| scope `25C`, `partial`, `full`, `na` | Temperature scope: 25 °C only; part of the grade's range; the full range; `na` = not temperature-scoped (abs max, mechanical, or a single stated temperature). |
| `check_pins`, `check_ambient` | Which pins, or the board ambient, the generated Zener wrapper checks against the row. |
| `owner: module / board / assembly` | Who must check a row the wrapper does not check. |
| UNVERIFIED | Wrapper result: a checked net has no declared voltage range. |
| waivable | A `25C` or `partial` row: a warning the designer may waive with a cited reason, not an error. |
