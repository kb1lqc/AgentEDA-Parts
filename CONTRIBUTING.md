# Contributing

All in Claude Code, in your `AgentEDA-Parts-dev` clone ([quick start](https://github.com/kb1lqc/AgentEDA#quick-start)).

## Add a part

1. "New branch for <part>", then drop the datasheet PDF (or paste its URL) and say "add this part".
2. Confirm the maker and part number the agent reads back.
3. "Run the gates", then "open the PR".

## Check the numbers

1. "Which rows of <part> still need a person?"
2. "Show me <part>:<key>". Compare the row with the datasheet crop; reply `ok`, or say what is wrong.
3. "Stamp the ok rows", approve at the prompt, then "open the stamp PR".

Formulas work the same way: "review the <part> formulas".

## Release

`/agenteda:release parts <version>`, then "bump Parts to <version>" in AgentEDA-Blocks.

Underneath: [docs/reference.md](docs/reference.md).

## Glossary

| Term | Meaning |
|---|---|
| rows that matter | Rows a person must tick: absolute maximums, package dimension and land rows (not assembly-test, mass or weight rows), junction-to-case and maximum junction temperature, every value a calculation uses (including a catalog series' temperature-coefficient rows), and the pinout. Rule: `docs/spec/review-view.md`. |
| derived | A value a script proves on every verify (catalog rows against the manufacturer export). Needs no tick. |
| used value not covered | A value the library uses that the review record does not cover yet (a catalog or variant key). It is not counted in k or n. |
| stamp | A person's entry in `review/<Mfr>/<Value>/stamps/<login>.toml` (row hash and date), written after ticking a row against the page image; read as `human:<login> <date> row <hash12>`. Never in the part's own folder. |
| checked, needs check, reference | Row states on the review page. |
| scope `25C`, `partial`, `full`, `na` | Temperature scope: 25 °C only; part of the grade's range; the full range; `na` = not temperature-scoped (abs max, mechanical, or a single stated temperature). |
| `check_pins`, `check_ambient` | Which pins, or the board ambient, the generated Zener wrapper checks against the row. |
| `owner: module / board / assembly` | Who must check a row the wrapper does not check. |
| UNVERIFIED | Wrapper result: a checked net has no declared voltage range. |
| waivable | A `25C` or `partial` row: a warning the designer may waive with a cited reason, not an error. |
