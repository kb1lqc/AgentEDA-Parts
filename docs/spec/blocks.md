# Using this library from a blocks repo

A blocks repo is any repository of circuit blocks that imports parts from this library. AgentEDA-Blocks is one;
anyone can keep their own. This library needs no PDFs and no manufacturer export to be used: those are for the
maintainers who verify numbers. A user needs a clone of this repo and Python 3.11+ with matplotlib (no pip package).

## What a block does
1. Loads a part with `lib.load("<Mfr>/<Value>")` and reads numbers only through `part.param(key)` or
   `part.inputs(fn)` (`docs/spec/lib-api.md`). Never retypes a datasheet number.
2. Before relying on a part, asks whether it is safe to use: `python3 tools/status.py <Value> [--json]`. Exit 0:
   released (every row that matters checked by a person). Exit 1: not released; the output lists the rows that need a
   check and the values used but not covered. Exit 2: unknown part. Its JSON carries the part's label
   (`docs/spec/labels.md`). `lib.label_section()` gives the same for the rows an analysis really read: the report's
   label (DRAFT, CHECKED or REVIEWED with the footprint state and counts) replaces `PASS (UNVERIFIED INPUTS)`.
3. After an analysis, writes the rows it read to `benches/<Block>/docs/design-analysis/library-inputs.json`.

## library-inputs.json (the one file this library reads from a blocks repo)
A JSON list, one object per row read (from `lib.used_inputs()`):

| Field | Meaning |
|---|---|
| `input` | `<Value>:<key>`, or `<Value>[<catalog value>]:<key>` for a selected capacitor, or `<Variant>:<key>` for a variant |
| `value` | the Value (directory name) |
| `key` | the row key |
| `dir` | the part directory relative to this repo's root, e.g. `components/Murata/GCM188` (used when it holds a `component.toml`; else the label is looked up by name) |

`python3 tools/review.py --block <Block> --blocks-repo <path>` (or `AGENTEDA_BLOCKS=<path>`) narrows the review page to
those rows. There is no default path. The file is written by the blocks repo, never by this one.

## Block equations
A block's reported or judged numbers come from registered equations (`docs/spec/equations.md`; the blocks repo spec adds
topic and block equations). Library equations live here and are called as `lib.load("<Mfr>/<Value>")` functions. A block's
own equation lives in the blocks repo: `blocks/<Block>/equations.py` + `equations.toml` (a topic: `equations/<topic>.py` +
`.toml`); ids `<Block>.<fn>`, `eq.<topic>.<fn>`. The analysis records each use as a case (`analysis/_eq.py`, file
`equation-cases.json` in the bench report), and a selection is declared `[[not_equation]]` with `key` and `reason`. Report
the count line of `python3 tools/equations.py check` (`equations: k of n checked (m FIX_FIRST)`, plus the exempt count in the
blocks repo). The blocks repo implements the same commands: `find`, `new`, `lint`, `check`, `dossier`, `probe`.
