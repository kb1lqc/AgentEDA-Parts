# Brief: equations (authoring and verifying; Haiku author, fresh Haiku verifier)

Format and rules: `docs/spec/equations.md` (read it once; do not restate it). Run every command from the repo root with
the pinned Python (`lib.equations.PINNED_PYTHON`, 3.12); on another minor version states read UNKNOWN.

## Roles
| Job | Who |
|---|---|
| Write the function, fill the record from a `new` stub | Haiku (the extractor, or an equations author) |
| Verify: `dossier` + `probe`, DS page images for datasheet kind | fresh read-only Haiku, never the author |
| Adversarial review: only when the verifier reports 5 or more high findings, or the equation drives a judged result | Sonnet, read-only |
| Stamp (`verified`) | a person, in their own shell, in a review PR of stamps only |
| Find, scaffold, lint, check, hash, page, index | tools |
Agents never stamp and never write `verified`. Tools print one line; agents return a table and paths, never files.

## Author: exact sequence
1. `python3 tools/equations.py find <terms>`. Reuse a registered equation (call it, or `extends` it) before writing one.
2. Write the pure function in `calc.py` (rules below). Datasheet equations get an `EXAMPLES` row from a number the DS prints.
3. `python3 tools/equations.py new <Value>:<fn>`: appends a stub. Fill every `TODO`: `title`, `cite`, one `latex` line per
   derivation step written from what the body computes, each symbol's `meaning` and `unit`, set `kind` (the stub says `TODO` unless the docstring starts `Not a DS equation`) and check the guessed `tex`.
4. `reuse_search`: the stub has the terms and the top 5 ids; edit it to say what you considered and why none was reused
   (`none found` is allowed with the terms).
5. `python3 tools/equations.py lint <Value> --notes` then `python3 tools/equations.py check <Value>`; fix until PASS. Fix the record;
   a finding that needs a body change is reported, not worked around. `stamp` refuses an equation with a lint ERROR
   (unit, literal, cite, extends, TODO). NOTES (`tex-missing`, `tex-uncovered`) are advisory: fix the obvious ones, declare
   intermediate quantities in `[equation.<fn>.locals]`, and list the rest for the verifier.
6. `python3 tools/verify.py components/<Mfr>/<Value>` (regenerates `docs/EQUATIONS.md` through `lib.readme`).
7. `python3 tools/equations.py dossier <Value> --out <scratch>/dossier.md`; give the path to the verifier.
8. Apply findings that cite the code, the DS or the spec; log the rest as open items in the PR description. One
   targeted re-run of `lint`, `check`, verify. The human review page: `python3 tools/equations.py page <Value> --out-dir DIR`.

## Verifier: read the dossier, never grep files
Per equation, in order: (1) cite names a real DS page, equation or table, and the `kind` is honest (datasheet, standard,
rearranged, model, estimate: say which in `cite` or `note`); (2) every latex line equals what the source computes (terms,
signs, exponents, rearrangement algebra); (3) symbol units match the signature units and SI floats; (4) `probe` hand-picked
points and the EXAMPLES inputs: `python3 tools/equations.py probe <id> name=value ...`; compare with the DS or a hand
calculation; (5) typ or curve values used as bounds; (6) literals, constants, helpers, `extends` base; read the dossier's Notes. No scratch scripts.
Report defects only, one per line: `severity | file:line | id | problem | evidence | fix`; none: "no problems" and the ids.

## Function rules
- Pure: floats in SI units, degC, no globals, I/O or module constants but `math`; every datasheet value, design value and
  assumption is an argument. Fixed constants of an iteration are named in the record's `constants`.
- Unit conversions (`1e3`, `1e-6`) go in `unit_scale`; any other literal is a `constants` entry or an argument.
- Private helper (`_name`): plumbing only (a loop, a tuple packing); the model arithmetic stays in the public function.
  The hash covers the helpers a function calls, so an edit to one stales the stamp.
- A selection (a value chosen by a search, not computed by a formula) is not an equation: no record here; a block declares
  it `[[not_equation]]` with `key` and `reason` (blocks repo spec).
- Never change a function body or a record of a stamped equation without saying so: it stales the stamp.

## `reuse_search` content
`find: <terms> -> <ids considered>`; the terms are the quantity, the operation and the unit words (`sense voltage ohm`).
Name every near match and the reason it was not reused (different inputs, other part's rows). Never write "none" without terms.

## Home
Part: a datasheet equation or a single-part relation (`calc.py` + `equations.toml` of that part). Several parts: topic
equation in the blocks repo. One block only: that block. Needs only one part's arguments: it belongs to the part.

## Never
- Stamp, edit `verified`, or edit `docs/EQUATIONS.md` by hand (regenerate it).
- Guess a number or an equation; read DS tables from text (page images only).
- Leave a `TODO`, a unit outside `UNITS`, or an undeclared literal; silence a finding by editing `lint`.
- Run a scratch script to check a value (use `probe`); read whole files to find an equation (use `find` and `dossier`).
- Change the CI Python version without changing `PINNED_PYTHON` and re-reviewing every equation.
- Use `basis` fields: the source-class field is not implemented yet.
