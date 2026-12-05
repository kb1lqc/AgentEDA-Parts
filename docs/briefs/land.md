# Brief: land rows and the `[land]` map (extractor, then a fresh verifier)

Goal: a part's footprint state reaches `VERIFIED` (`docs/spec/labels.md`) from datasheet land rows a human can stamp.
You receive: this brief's path, the part directory, the land-pattern PDF path(s), a scratch dir. Writable: the part's
`component.toml` only. Never edit `review/`, `.kicad_mod`, `.kicad_sym`, `.zen` or `calc.py`; never write `verified`.

Tool, before and after: `python3 -m lib.land <Value>` prints the pads, the measured quantities, each mapped row against
the footprint, and the state. Footprint numbers are for orientation only: rows come from the drawing, never from it.

## Extractor
1. Find the land pattern (`pdftotext -layout` only to locate the page; read the drawing as a page image,
   `pdftoppm -r 200 -f N -l N -png`). Where vendors put it:
   - TI: "Example Board Layout" near the end, per package code (e.g. DGS0010A); values in parentheses are reference,
     store them typ-only (`tol` default 0.01 mm).
   - Panasonic chip resistors: not in the series datasheet; a separate "Surface Mount Resistors Land Pattern"
     document (DMM0000COL17), ranges per size row: store min and max as printed. Read the size row the part uses
     (e.g. 1608 (0603)), not ERJ3LW/3BW or the wide-terminal table.
   - Vishay power resistors: "SOLDER PAD DIMENSIONS" table in the datasheet, inches with mm in brackets, per
     resistance range: use the row for the part's `res_range`.
   No land pattern in any document you have: stop and report (never fill from the footprint or IPC by yourself).
2. One `[param.land_<x>]` row per printed dimension: kind `mechanical`, unit `mm`, `symbol` = the drawing letter, the
   printed min/max or typ, `conditions` naming the package/size row, and a `note` saying what the letter spans on the
   drawing (e.g. "gap between inner land edges", "centre to centre of the two pad rows"). A land pattern from a second
   document cites it as `DS p.<n> (<FILE>.pdf), <figure>, <row>, column <letter>` (the cite hook rejects other forms).
3. `[land]` maps quantities to rows (labels.md). Words to get right: `pad_w` is along the row, `pad_l` across it;
   `row_span` is centre to centre (check the extension lines sit on pad centres, not edges); `outer_len` is outer edge
   to outer edge along a one-row footprint (two-pad parts may use `pad_gap` + `outer_len` instead of `pad_w`).
4. A quantity the checker needs that is not printed (only derivable from two letters): stop and report with options.
   A derived row needs the owner's decision, named in its note with the formula and worst-case bounds.
5. Run `python3 -m lib.land <Value>`. `DIFF`: report each difference, never change a row or the footprint to pass.
   `UNCHECKED` with "land check v1: ..." (e.g. a Kelvin footprint with two pad sizes): report it; the part needs a
   human comparison, recorded as an open item in the PR.

Report: `key | min/typ/max | unit | cite | what the letter spans`, the `[land]` map, the `lib.land` state line, every
judgement call (letter meanings first).

## Verifier (fresh, read-only)
Render the page yourself and check: each value and unit as printed and from the right package/size/range row; each
letter's span against its note, the comment block and the `[land]` quantity (along vs across wording); `row_span`
centre to centre; derived bounds recomputed with `python3`; pad count, pin 1 and pad orientation of the `.kicad_mod`
(pad lines only) against the drawing; no `verified` field; the `lib.land` state. Return defects only,
`severity | file:line | problem | evidence | fix`, or `NO DEFECTS` with one line per check.

After merge the new land rows are `NEW` in the ledger: a human stamps them (`agenteda review show <Value>`).
