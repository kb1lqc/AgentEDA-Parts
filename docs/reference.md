# Reference: what the agent runs

You work in Claude Code ([README](../README.md)); this page is what the agent and CI run underneath, for anyone who wants to look. Links are relative to this folder.

## Row classes

| Class | What | Checked by |
|---|---|---|
| Derived | Catalog values decoded from a manufacturer part number and export | A script, on every check. No tick. |
| Human | Anything read from a datasheet table, figure or equation: absolute maximums, thermal limits, package and land rows, the pinout, every value a calculation uses | A person, on the page image. One tick per row. |
| Reference | Everything else (test limits, assembly, mass) | Nobody. Shown, never used by an analysis. |

## Use a part

```python
from lib import load, Param, wca, table

ina = load("TexasInstruments/INA821IDGK")
rg = Param.tol(2.61, 0.001, "kohm")                                      # design choice
g = wca(ina.calc.gain, rg=rg)                                             # worst case over all min/max corners
vos = wca(ina.calc.vos_rti, unit="V", g=20.0, **ina.inputs("vos_rti"))
print(table([("Gain", g, ""), ("Offset (RTI)", vos, "full temperature")]))
```

`typ` is the function at every typ input. `min` and `max` are the lowest and highest results over all 2^n
combinations of input min and max. A missing bound is an error, never a guess.

Is a part safe to use? `python3 tools/status.py <Value>` (add `--json` for a script): released, or the rows still
needing a check. Using a part needs no PDFs and no manufacturer export; those are for people who check numbers.
Each part's README is its reference: every value with its cite, conditions and notes. Worked designs live in a blocks repo ([docs/spec/blocks.md](spec/blocks.md)). Use only values from `component.toml` (through `part.param(key)` or `part.inputs(fn)`);
if a number you need is missing, say so rather than estimating it.

## Check a part (human)

Every human-class row ("Row classes" above) is checked by a person against the datasheet page image before it counts. Derived
rows need no tick. A review PR contains only stamps. Full steps:
[Verify parameters](#verify-parameters-the-human-check).

```sh
python3 tools/review.py INA229AIDGS                     # check one part
python3 tools/review.py --list-blocks                    # circuit blocks you can check
python3 tools/review.py --block INA229HighSideMonitor    # only the rows that block reads
```

- Run it in your own terminal. The page lists each row with its datasheet crop and one tick box. (In Claude Code, the
  same check runs one row per turn.)
- Tick a row only when it matches the page. Wrong: fix the TOML, run `python3 tools/verify.py --regen`. Unclear: leave it unticked and open an issue.
- `--block` and `--list-blocks` read a blocks repo (AgentEDA-Blocks, or your own): pass `--blocks-repo <path>` or set `AGENTEDA_BLOCKS`. The one file read from it is described in [docs/spec/blocks.md](spec/blocks.md).

## Python environment

Equation hashes and stamps (`docs/spec/equations.md`) need exactly Python 3.12, the version CI uses. Other tools
accept 3.11+, but on any other version equation states read `UNKNOWN` and `tools/equations.py stamp` refuses.
A virtual environment keeps this separate from the system Python:

Easiest: [`uv`](https://docs.astral.sh/uv/) downloads Python 3.12 if the machine lacks it (install once with
`brew install uv` or `curl -LsSf https://astral.sh/uv/install.sh | sh`):

```
uv venv --python 3.12 .venv && uv pip install --python .venv matplotlib
source .venv/bin/activate        # Linux and macOS
.venv\Scripts\activate           # Windows (cmd or PowerShell)
python --version                 # must print Python 3.12.x
```

Without `uv`, if 3.12 is already installed: `python3.12 -m venv .venv`, activate, `python -m pip install matplotlib`.
Or `conda create -n agenteda python=3.12 matplotlib`.
Run every `python3 tools/...` command from the activated environment.

## Use in a Zener module

```zen
INA = Module("github.com/kb1lqc/AgentEDA-Parts/components/TexasInstruments/INA821IDGK/INA821IDGK.zen")
INA(name="U1", VS_P=Power("V15", voltage="15V 5%"), VS_N=Power("VN15", voltage="-15V 5%"),
    IN_P=Net("SNS_P", voltage="0V to 130mV"), IN_N=Net("SNS_N", voltage="0V"), RG1=Net("RG1"), RG2=Net("RG2"),
    REF=Net("REF", voltage="0V"), OUT=Net("VOUT"), ambient=ambient, derate=derate)
```

Run `pcb sync`. Every checked net needs a declared voltage range, or the build reports UNVERIFIED. Each part's README
lists which of its rows the wrapper checks ("Zener checks").

## Check

```sh
python3 tools/verify.py            # after every change: builds the parts you changed and runs every check
python3 tools/verify.py --all      # every part (what CI runs)
```

`verify.py` runs `lib.check`, `lib.zen`, `lib.readme`, the datasheet review check, `pcb build -Wstyle -Dwarnings` on each
part, and the unit tests. It prints one PASS line, or the first five failures and a log path.

## Setup

- Python 3.12 exactly (the CI version; equation hashes and stamps are valid only on it, other versions show `UNKNOWN` and
  refuse to stamp) with matplotlib, in a virtual environment: recipe above, "Python environment"
- poppler, for page images: `brew install poppler` (macOS) or `sudo apt-get install poppler-utils` (Debian/Ubuntu)
- pcb 0.4.x, the Zener toolchain (https://docs.pcb.new). This repo pins `pcb-version = "0.4"` in `pcb.toml`.
  Check with `pcb --version`.
- GitHub CLI, signed in: `brew install gh`, then `gh auth login`
- KiCad conversion tools only if a vendor file is Altium-only (see `docs/KICAD.md`).

```sh
git clone https://github.com/kb1lqc/AgentEDA-Parts.git
cd AgentEDA-Parts
python3 tools/verify.py --help
python3 -c "import matplotlib; print(matplotlib.__version__)"
```

Work on a branch, never on `main`: `git switch -c add/<Value>`.

## The two layers

| Layer | Files | Who edits it |
|---|---|---|
| Data and math | `component.toml`, `calc.py`, `catalog.csv` (MLCC series) | People and AI, checked against the datasheet |
| Circuit capture | `<Value>.zen`, `pcb.toml` | Nobody: generated by `python3 -m lib.zen` |

Do not put a datasheet number or equation in a `.zen` file. Change the TOML and regenerate.

## Add a component

Read `docs/spec/extract.md` for the defaults used for every judgement call. The full procedure is in CLAUDE.md.

1. **Check the part.** Note the datasheet revision, date, package and grade. If the datasheet covers several packages
   or grades and you do not know which one you need, ask the maintainer before going on.
2. **Put the files in place.** Both folders are git-ignored:
   - Datasheet PDF: `docs/datasheets/`
   - Vendor symbol, footprint and STEP: `docs/vendor/<Value>/`
   - Every other sheet a cite names (`DS p.<n> (<file>.pdf)`) goes in `docs/datasheets/` under that filename. One PDF
     can serve several parts.
   - Check each download is for this part and package. Altium-only files are converted per `docs/KICAD.md`.
3. **Make the part folder.** `--datasheet-url` is required; it is recorded, not fetched.

   ```sh
   python3 tools/scaffold.py <Mfr> <Value> --datasheet-url <https link to the PDF>
   ```

4. **Fill `component.toml`.** Every number gets min, typ, max, unit, conditions, scope and a `cite` naming the page.
   Format: `docs/SPEC.md` (index) and `docs/spec/`. Never copy a number from memory or from another part. A `note` is
   one or two sentences: the fact a reader needs to use the row. Longer reasoning goes in the Decision Log.
5. **Write `calc.py`.** One function per datasheet equation, each citing its page. Format: `docs/spec/lib-api.md`. Equation
   records (`equations.toml`, find before writing, human stamp): `docs/spec/equations.md`, `python3 tools/equations.py`.
6. **Fix the symbol and footprint.** Rules: `docs/KICAD.md`.
7. **Generate.** Do not edit these by hand.

   ```sh
   python3 -m lib.zen
   python3 -m lib.readme
   ```

   `lib.readme` also refreshes `docs/PARTS.md` (the parts index), `docs/EQUATIONS.md` (the equations index) and the count at the top of `README.md`.
8. **Run the gate.**

   ```sh
   python3 tools/verify.py                  # the folders you changed; prints PASS or the first 5 failures
   python3 tools/verify.py --regen          # only when the generated files are meant to change
   ```

   With no folder names it checks the parts you changed; with no changes it stops with `nothing was built`. If it
   reports a stale `review/review.toml`, run it with `--regen` and commit the updated file. CI fails a PR whose
   `review/review.toml` is stale.
   For a catalog series (MLCC), also run the export check with the manufacturer export in `docs/datasheets/`:
   `python3 -m lib.catalog export-check <export.csv> components/<Mfr>/<Value>`. On MATCH it writes
   `review/export_check.toml`; commit it. Derived rows then need no tick. When the export is refreshed, regenerate the
   committed subset (`python3 -m lib.catalog export-subset <export.csv>`, writes `docs/exports/`) and every record.
9. **Open a pull request** with `gh pr create`. This PR holds the part, its generated files and the export record, with
   no human stamps. The human check comes next, in its own PR (below). CI runs `tools/verify.py --all`. Rows still awaiting a human check do
   not fail CI. A bot comment on the PR shows `<k> of <n> rows that matter checked` for each part the PR changes.

### Part types

| Type | When | Example |
|---|---|---|
| Single part | One orderable | `TexasInstruments/TPS48000QDGXQ1` |
| Family (`variants.toml`) | Same package, different grade or option | `AnalogDevices/LTC4364MS`, `TexasInstruments/INA241DGK` |
| Value series | The datasheet prints the part-number rule and a regular value set | `Panasonic/ERJ-3EKF`, `Panasonic/ERA-3AEB` |
| Value series with tolerance options | Several tolerances, each with its own range | `Vishay/WSK2512` |
| Catalog series | Irregular availability; values from a manufacturer export, cross-checked by decoding each part number | `Murata/GCM188` |

## Verify parameters (the human check)

Run this in your own terminal, not an agent's, from the repo root, with the PDFs in `docs/datasheets/` and poppler
installed (see Setup). A person ticks each row; no agent runs this tool. Do the check on a `review/<part>-<login>-<date>`
branch whose PR contains only stamps (your `review/<Mfr>/<Value>/stamps/<login>.toml`, the ledger and the top-level
summaries; never a file under `components/`); fixes to numbers, code or docs go in a separate PR.

```sh
python3 tools/review.py INA229AIDGS                     # one part (its folder name under components/<Mfr>/)
python3 tools/review.py INA229AIDGS TPS48000QDGXQ1      # several parts
python3 tools/review.py                                 # every part
python3 tools/review.py --list-blocks                   # the circuit blocks you can review
python3 tools/review.py --block INA229HighSideMonitor   # only the rows that block reads
python3 tools/review.py INA229AIDGS --dry-run           # try the page; shows the commands the button would run, runs none
```

### Circuit blocks

`--list-blocks` and `--block` read a blocks repo (for example AgentEDA-Blocks, or your own), not this one. Point them at your checkout with
`--blocks-repo <path>` or the `AGENTEDA_BLOCKS` environment variable (the same variable `tools/risk_rank.py` reads).
There is no default folder: without either, the tool refuses and says so.

- A block is listed only after its `analysis.py` has written
  `benches/<Block>/docs/design-analysis/library-inputs.json` in that repo. Run the block's analysis first.
- `--block` narrows the page to the rows that block reads. It never changes a part's status.

The page opens in your browser. It starts with one status line per part, then shows the rows that matter, grouped
into Limits, Used by equations, and Pins & package. Each row has its statement, the datasheet crops, and one tick box.
Rows with no tick box say why (usually `Fix first`, or missing evidence; run `python3 tools/verify.py <folder>`).
Full rules: `docs/spec/review-view.md` and `docs/spec/review.md`.

### Three outcomes

- **Matches:** tick it.
- **Wrong:** leave it unticked. Fix the TOML with the correct number and cite, run `tools/verify.py --regen`, and
  commit `review/<Mfr>/<Value>/review.toml` too. Never stamp a wrong row.
- **Unclear:** leave it unticked and open an issue. `.review-cache/<Mfr>/<Value>/github-issue.md` has the text.

### What to compare

- value and sign (a minus sign matters)
- unit
- min, typ and max, in the right column (read the table header image)
- conditions: temperature, voltage, load, package
- footnotes that change the value
- the cite: right table, right page, right row

### Press Stamp

Compare, tick, then press **Stamp N rows and open PR**. The tool needs a clean working tree (untracked files are
fine). It makes a branch `review/<parts>-<login>-<date>` from `origin/main`, runs `tools/stamp.py` on the ticked
rows, regenerates the affected parts, commits, pushes and opens the PR. If `stamp.py` refuses, it returns to your
branch and deletes the new one. If `verify` fails, it stops and leaves the changes uncommitted for you. `--dry-run`
shows the commands and runs none.

Each stamped row gets one line: your GitHub account, the day, and the row's numbers as you saw them. No datasheet
file hash is part of it, so it does not matter which copy of the PDF you compared against:

```toml
verified   = "human:<github-login> <YYYY-MM-DD> row <row-hash first 12>"
```

The pinout has its own line under `[pinout]` (`... pins <pins-hash first 12>`). If the row or a pin changes later,
the stamp stops matching and the row needs a check again. A new datasheet revision does not lapse stamps; a person
decides whether a revision changes a row. CI (`tools/check_stamps.py`) fails a PR whose new human stamp names anyone other
than the PR author.

Fallback, by hand: `python3 tools/stamp.py <Value>:<key>`, then `python3 tools/verify.py --regen <folder>`. Stamp
refusals and their fixes are listed in `docs/spec/review.md`.

## Release

`.github/workflows/release.yml` creates component tags by itself. It runs on every push to `main` that changes
`components/**`, and `automerge.yml` starts it after CI merges a part PR. It runs the full gate, asks
`pcb publish --check` which component tags `main` needs, and creates exactly those. Stamp-only merges create none.
The library tag `vX.Y.Z` stays a manual run (Actions, "release", mentor only): give a version and turn off `dry_run`
once the plan in the run summary is right. A manual run is a **dry run by default**.
