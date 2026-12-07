# Maturity labels (v1)

Computed by `lib/label.py`, never typed. Plan: AgentEDA `docs/plan.md`, "Maturity labels". Every output carries two
labels: **design maturity** and **footprint state**. Labels are not failures: a DRAFT part builds, analyses and
releases; only broken checks fail (`lib.check` ERROR, a failing build or test).

## Design maturity (per part)

| Label | When |
|---|---|
| `DRAFT` | Any of: `[part] quick = true` (quick import, not fully extracted); a row with `source = "text"` (a number read from the PDF text layer, not a page image); footprint state not `VERIFIED`; a `lib.check` ERROR. |
| `CHECKED` | None of the above. Rows may still be unstamped. |
| `REVIEWED` | `CHECKED`, and every row that matters has a current human stamp (`docs/spec/review-view.md`; "released" in the tools means this). A stamp counts once it is on `main`; no tag is needed (`docs/spec/stamps.md`). |

`reasons` lists why a label is not one level higher. Counts: rows that matter, rows checked, unstamped rows,
text-derived rows, check errors.

## Composite (an analysis or a block)

`lib.label.composite(lib.component.read_rows(), extra_draft=[...], unstamped_formulas=n)`: the parts are those whose
rows the analysis read. A composite is never higher than its lowest input:
- `DRAFT` when any part it reads is a draft part (quick, footprint not `VERIFIED`, or `lib.check` errors), any row it
  reads is text-derived, or the caller adds a reason (stale report, unmerged dependency, glue part that is not a library
  part);
- `CHECKED` when not DRAFT but a row it read, or a formula it called, has no current human stamp;
- `REVIEWED` otherwise.

The line (`lib.label.line`): `DRAFT · fp 2 DIFF, 1 UNCHECKED · 4 draft parts · 210 unstamped rows · 3 unstamped
formulas · 1 of 9 reqs UNCHECKED`; zero counts are left out. JSON carries `schema = "agenteda.label/1"`.

## Footprint state (per part)

| State | When |
|---|---|
| `VERIFIED` | A `[land]` map ties each measured quantity to a datasheet land row, and every mapped row passes (`lib/land.py`). |
| `DIFF` | A mapped row fails; each difference is listed (quantity, row, datasheet value, footprint value). |
| `PLACEHOLDER` | `[part] footprint_source = "kicad-stock:<Lib>:<Name>"` (a KiCad stock footprint matched by package) and no `[land]` map. A stand-in, never `VERIFIED` by itself. |
| `UNCHECKED` | No `[land]` map, an incomplete one, or a footprint land check v1 cannot measure. |

`footprint_source` (optional): `vendor` (default), `dropped-in`, or `kicad-stock:<Lib>:<Name>`.

### Land rows and the `[land]` map

Land numbers are ordinary `[param.<key>]` rows (kind `mechanical`, unit `mm`; `pad_count` unitless), read from the
datasheet's recommended land pattern on the page image and cited like any row. They enter the review ledger and get
human stamps like any row. A `[land]` table maps quantities to those rows; it holds no number except `tol`:

```toml
[land]
pad_gap = "land_a"   # the DS drawing's letter a: the map records its meaning
pad_w   = "land_b"
pad_l   = "land_c"
# tol = 0.01         # mm, for typ-only rows; default 0.01 (DESIGN CHOICE: the resolution DS drawings print)
```

Quantities: `pad_count`, `pitch`, `pad_gap` (pitch - pad_w), `pad_w` (signal pad side along its row), `pad_l` (side
across its row), `row_span` (centre to centre of opposite rows), `row_gap` (inner edges), `row_outer` (outer edges),
`ep_w`, `ep_l` (exposed pad, footprint x and y), `outer_len` (one-row footprint only: outer edge of the first pad to outer edge of the last, the chip vendor's b). A row with min and max passes when the footprint value is inside the
range; a typ-only row when it is within `tol`; `pad_count` exactly. `VERIFIED` needs `pad_w` (on a two-pad footprint
`pad_gap` and `outer_len` may stand in for it), `pad_l`, `pitch` or `pad_gap`, a row quantity when the footprint has
two or more rows, and `ep_w` and `ep_l` when it has an exposed pad.

Kelvin footprints (4-terminal current sense) add six quantities, in mm; "along" is the axis on which the two force pads
differ most, "across" the other: `force_len` (force pad size along), `force_gap` (inner edge to inner edge of the two
force pads along), `sense_len` (sense pad size along), `sense_wid` (sense pad size across), `fs_gap` (across gap, edge to
edge, between the force and sense pad of one end), `end_span` (across extent of one end's force and sense pads, outer
edge to outer edge). A footprint is Kelvin when it has exactly 4 pads of exactly two sizes, two of each (larger =
force, smaller = sense), each end of the long axis holds one force and one sense pad, and the two ends match after a
180-degree turn about the centre. Sense pads must be flush with the outer edge of their end's force pad (DESIGN CHOICE:
the Vishay WSK drawing shares one extension line); an inset one is reported as `kelvin: sense pad not flush with force
pad outer edge` and stays `UNCHECKED`. `VERIFIED` for a Kelvin footprint needs `pad_count` and all six quantities mapped
and passing, by the same rules; `pitch`, `pad_w`, `pad_l` and the row quantities are not measured for it.

The meaning given to a drawing's letter is a judgement: it is reviewed in the pull request that adds the map.

v1 measures footprints whose signal pads share one non-square size, one pitch and one row span (two-terminal chips,
SO/SOP/SSOP, QFN/DFN with one exposed pad, QFP) and the Kelvin case above (4-terminal current-sense resistors). Other footprints stay `UNCHECKED` with the reason.

## Quick import

`tools/scaffold.py --quick` (behind `agenteda part quick`): `[part] quick = true`, `[[pin]]` skeleton from the
symbol (`tools/pins_from_sym.py`), function and cite filled from the DS pin table, and only the rows the design needs
extracted. `lib.check` reports a quick part's missing `calc.py`, INPUTS and EXAMPLES at level `DRAFT` (not counted as
failures); every other check applies. The symbol is checked against the `[[pin]]` table by `lib.check` (exact number,
name and type). `--stock-footprint <Lib>:<Name>` copies a KiCad stock footprint (state `PLACEHOLDER`). Remove
`quick` only when the part is fully extracted (`docs/briefs/extractor.md`).

## Commands

- `python3 -m lib.label [Value ...] [--all] [--json]`: one label line per part; exit 0. Human stamps from
  `$AGENTEDA_STAMPS_FROM` when set (`docs/spec/stamps.md`, "Stamp source").
- `python3 -m lib.land <Value | components/<Mfr>/<Value>> [--json]`: the measured pads and quantities, then each mapped
  row against its datasheet value and the footprint state; exit 2 when the part is not found or ambiguous.
- `python3 tools/status.py <Value> [--json]`: the release status with the label line, reasons and footprint findings.
