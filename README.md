# AgentEDA-Parts

[![verify](https://github.com/kb1lqc/AgentEDA-Parts/actions/workflows/verify.yml/badge.svg)](https://github.com/kb1lqc/AgentEDA-Parts/actions/workflows/verify.yml) [![release](https://img.shields.io/github/v/tag/kb1lqc/AgentEDA-Parts?filter=v*&sort=semver&label=release)](https://github.com/kb1lqc/AgentEDA-Parts/tags)

A component library where every number is cited to its datasheet page and checked by a person before a design relies
on it. Each part carries its data, its datasheet equations, KiCad files and a Zener wrapper.

## Quick start

Install the AgentEDA plugin and say "set me up" ([quick start](https://github.com/kb1lqc/AgentEDA#quick-start)). Then
open Claude Code in your `AgentEDA-Parts-dev` clone.

## Usage

| Say | You get |
|---|---|
| "Is INA229AIDGS safe to use?" | Its label and why it is not higher |
| Drop a datasheet PDF: "add this part" | The part, imported and cited |
| "Which rows still need a person?" | The list |
| "Show me INA229AIDGS:vs_abs" | The row beside its datasheet crop; reply `ok` |
| "Stamp the ok rows" | Your check, recorded after you approve it |
| "Run the gates" | PASS or FAIL |

## Parts

<!-- review-status:start -->
34 parts from 7 manufacturers. One line per part, by manufacturer: [docs/PARTS.md](docs/PARTS.md). Review status is computed, never listed here, so a stamp changes no generated file (docs/spec/stamps.md): `python3 tools/status.py [<Value>]`, `agenteda status`, or ask in Claude Code, "Is <Value> safe to use?"
<!-- review-status:end -->

## Documentation

- [Contributing](CONTRIBUTING.md): adding a part, checking numbers, releasing, glossary
- [Reference](docs/reference.md): what runs underneath, the Python API, using a part in Zener
- Formats: [docs/SPEC.md](docs/SPEC.md), [docs/KICAD.md](docs/KICAD.md)
