# Component library: datasheet numbers, equations, KiCad

[![verify](https://github.com/kb1lqc/AgentEDA-Parts/actions/workflows/verify.yml/badge.svg)](https://github.com/kb1lqc/AgentEDA-Parts/actions/workflows/verify.yml) [![release](https://img.shields.io/github/v/tag/kb1lqc/AgentEDA-Parts?filter=v*&sort=semver&label=release)](https://github.com/kb1lqc/AgentEDA-Parts/tags)

Electronic parts as data: every pin, rating and electrical number from the datasheet, each with its page cite, plus the
datasheet's equations and the KiCad files. Circuit blocks use these numbers as worst-case limits, so one rule decides
who checks them: **a person checks what a machine cannot.**

| Class | What | Checked by |
|---|---|---|
| Derived | Catalog values decoded from a manufacturer part number and export | A script, on every check. No tick. |
| Human | Anything read from a datasheet table, figure or equation: absolute maximums, thermal limits, package and land rows, the pinout, every value a calculation uses | A person, on the page image. One tick per row. |
| Reference | Everything else (test limits, assembly, mass) | Nobody. Shown, never used by an analysis. |

## Start

Everything happens in Claude Code with the AgentEDA plugin:
[install it and say "set me up"](https://github.com/kb1lqc/AgentEDA#start). Library work happens in your
`AgentEDA-Parts-dev` clone, never in the pinned `AgentEDA-Parts` checkout that blocks read.

## Then just ask

| Say | You get |
|---|---|
| "Where does the library stand?" | Every part's label, and what changed since the last release |
| "Is INA229AIDGS safe to use?" | Its label, and why it is not higher |
| Drop a datasheet PDF in, or paste its URL: "add this part" | The part imported as DRAFT, then filled with the rows your design needs |
| "Which rows still need a person?" | The list, grouped by cause |
| "Show me INA229AIDGS:vs_abs" | The row beside its datasheet crop. Reply `ok` or say what is wrong |
| "Stamp the ok rows" | One stamp command, shown at the permission prompt. Your approval is the stamp |
| "Review the WSK2512 formulas" | One formula card at a time. Reply `ok`, then "stamp the ok formulas" |
| "Run the gates" | One PASS or FAIL line |
| `/agenteda:release parts v0.14.0` | The release plan, then the release after you approve it |

Every part carries a computed label, such as `DRAFT · fp UNCHECKED` ([docs/spec/labels.md](docs/spec/labels.md)).
Agents never stamp: a stamp is written only by the one command you approve at the permission prompt.

## Parts

The list grows with the library, so it lives in [docs/PARTS.md](docs/PARTS.md), one section per manufacturer. "Status"
counts the rows that matter that a person has checked ([glossary](CONTRIBUTING.md#glossary)). Each part's own README
lists every value with its cite.

<!-- review-status:start -->
34 parts from 7 manufacturers, 7 released (every row that matters checked by a person). One line per part, by manufacturer: [docs/PARTS.md](docs/PARTS.md). Is a part safe to use? Ask in Claude Code: "Is <Value> safe to use?"
<!-- review-status:end -->

## More

- Worked examples: [AgentEDA, "Examples"](https://github.com/kb1lqc/AgentEDA#examples-all-in-claude-code).
- What the agent and CI run underneath (the Python API, Zener use, checks, the stamp tools):
  [docs/reference.md](docs/reference.md).
- Data and equation format: [docs/SPEC.md](docs/SPEC.md). KiCad rules: [docs/KICAD.md](docs/KICAD.md).
