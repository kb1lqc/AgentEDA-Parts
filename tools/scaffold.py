#!/usr/bin/env python3
"""Create a part scaffold: components/<Mfr>/<Value>/ with an empty pcb.toml, a header-only equations.toml (comment only:
records start with `tools/equations.py new <Value>:<fn>`, docs/briefs/equations.md), a component.toml template and the vendor
KiCad files. Exit 0 = created (items OK, or UNSURE for a missing STEP), 1 = FAIL (nothing is written).

Usage (repo root): python3 tools/scaffold.py <Mfr> <Value> --datasheet-url <vendor http(s) URL> [--root R]
       [--quick] [--stock-footprint <Lib>:<Name> [--kicad-footprints DIR]]

--quick (the DRAFT import behind `agenteda part quick`, docs/spec/labels.md "Quick import"): [part] gets `quick = true`
and the [[pin]] skeleton comes from the symbol (tools/pins_from_sym.py: number, name, vendor type; function and cite
left empty for the extractor to fill from the DS pin table). A quick part is labelled DRAFT until it is fully extracted;
lib.check reports its missing calc.py, INPUTS and EXAMPLES as DRAFT, not as failures.
--stock-footprint: take the footprint from KiCad's stock library (DIR/<Lib>.pretty/<Name>.kicad_mod; DIR defaults to
$KICAD_FOOTPRINT_DIR, then /usr/share/kicad/footprints) instead of docs/vendor, and record
`footprint_source = "kicad-stock:<Lib>:<Name>"`: footprint state PLACEHOLDER until a [land] map verifies it.

Vendor files come from docs/vendor/<Value>/ (the N density lives there; L and M are moved to <Value>_unused/, which is
never read). Exactly one *.kicad_sym is required. *.kicad_mod: one, or among several exactly one ending -N, or exactly
one not ending -L/-M; otherwise FAIL (ambiguous). STEP (*.step, *.stp): zero = UNSURE, `step = "none"` (open item,
docs/CLAUDE.md "STEP missing"); several = FAIL. Files are copied as <Value>.kicad_sym / .kicad_mod / .step.
The component.toml template lists every field of docs/spec/extract.md with an EMPTY value and one empty [[pin]]:
`python3 -m lib.check` rejects it until the part is filled in, so a scaffold cannot pass as a part. FAIL if the
directory exists, a vendor file is missing or ambiguous, Mfr/Value is not a plain directory name, or the datasheet URL
is missing or not http(s) (it is recorded in datasheet_url, never fetched; docs/spec/review.md).
Output (sorted, no timestamps): one `item | status | reason` line each, then a summary line.
"""
import argparse
import os
import re
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from lib.equations import EQUATIONS_HEADER  # noqa: E402

STOCK_DIRS = ("/usr/share/kicad/footprints",)
STOCK_RE = re.compile(r"^[A-Za-z0-9_.+-]+:[A-Za-z0-9_.+-]+$")


def stock_dir(given=None):
    """The KiCad stock footprint directory: --kicad-footprints, $KICAD_FOOTPRINT_DIR, then the usual install path."""
    for d in (given, os.environ.get("KICAD_FOOTPRINT_DIR"), *STOCK_DIRS):
        if d and Path(d).is_dir():
            return Path(d)
    return None


def pin_skeleton(sym):
    """([[pin]] TOML text, (OK, UNSURE, FAIL) counts) from the symbol via pins_from_sym (no DS index: names UNSURE)."""
    import pins_from_sym as pfs
    pins, head, fatal = pfs.run(str(sym))
    text, c = pfs.render(pins, head, fatal)
    return text, (c.get("OK", 0), c.get("UNSURE", 0), c.get("FAIL", 0))

PIN_TEMPLATE = '''[[pin]]
number   = ""   # pin number as printed
name     = ""   # verbatim; a printed minus or en dash is ASCII "-"
type     = ""   # KiCad electrical type: input output bidirectional tri_state passive free unspecified power_in
                # power_out open_collector open_emitter no_connect
function = ""   # short, from the datasheet pin table
cite     = ""   # DS p.<printed page>, <table or figure title>, <row>
'''

TEMPLATE = '''# SCAFFOLD for {value}: every value below is EMPTY on purpose. `python3 -m lib.check` fails until all are filled.
# Format contract: docs/spec/extract.md. Fill from the datasheet page images; never guess a number.

[part]
value           = ""   # directory name: {value}
mpn             = ""   # exact orderable number with reel suffix
manufacturer    = ""   # as printed in the datasheet
description     = ""   # one line
category        = ""   # snake_case part kind
package         = ""   # package name and drawing code as printed
datasheet_url   = "{url}"   # recorded from --datasheet-url, not fetched
datasheet_file  = "docs/datasheets/<file>.pdf"   # git-ignored; replace <file>
datasheet_rev   = ""   # document number / revision as printed
datasheet_date  = ""   # YYYY-MM as printed
kicad_symbol    = "{value}.kicad_sym"
kicad_footprint = "{value}.kicad_mod"
step            = "{step}"   # "embedded" | "<file>.step" | "none"
{extra}
# One [[pin]] per package pin, exactly matching the symbol (names verbatim from the datasheet).
{pins}
# One [param.<key>] table per datasheet row (snake_case key; _25c / _full when both exist). Required fields:
# name, kind (abs_max|rec_op|electrical|thermal|mechanical), scope (25C|full|partial|na), unit, conditions, cite,
# plus min/typ/max or text. Every abs_max and rec_op row also needs check_pins, check_ambient or unchecked.
'''


def pick_mod(mods):
    """The N-density footprint among candidates, or None when it cannot be decided."""
    if len(mods) == 1:
        return mods[0]
    n = [m for m in mods if m.stem.endswith("-N")]
    if len(n) == 1:
        return n[0]
    plain = [m for m in mods if not m.stem.endswith(("-L", "-M"))]
    return plain[0] if len(plain) == 1 else None


def plan(root, mfr, value, url=None, stock=None, kicad_dir=None):
    """([(item, status, reason)], copies) where copies = [(src, dst name)]; any FAIL means do nothing.
    stock: "<Lib>:<Name>" takes the footprint from the KiCad stock library instead of docs/vendor."""
    items, copies = [], []
    if not url or not re.match(r"^https?://\S+$", url) or '"' in url:
        items.append(("datasheet_url", "FAIL", "missing or not http(s): give --datasheet-url <vendor URL of the PDF>"))
    for label, name in (("Mfr", mfr), ("Value", value)):
        if not name or name.startswith(".") or "/" in name or "\\" in name or name in ("..", "."):
            items.append((label, "FAIL", f"not a plain directory name: {name!r}"))
    if items:
        return items, copies
    dest = root / "components" / mfr / value
    if dest.exists():
        items.append(("directory", "FAIL", f"{dest.relative_to(root)} already exists"))
        return items, copies
    vend = root / "docs" / "vendor" / value
    if not vend.is_dir():
        items.append(("vendor", "FAIL", f"missing: docs/vendor/{value}/"))
        return items, copies
    files = sorted(p for p in vend.rglob("*") if p.is_file())
    for kind, suffixes, dst in (("symbol", (".kicad_sym",), f"{value}.kicad_sym"),
                                ("footprint", (".kicad_mod",), f"{value}.kicad_mod"),
                                ("step", (".step", ".stp"), f"{value}.step")):
        found = [p for p in files if p.suffix.lower() in suffixes]
        if kind == "footprint" and stock:
            lib_, _, name = stock.partition(":")
            d = stock_dir(kicad_dir)
            src = d / f"{lib_}.pretty" / f"{name}.kicad_mod" if d else None
            if not STOCK_RE.match(stock):
                items.append((kind, "FAIL", f"--stock-footprint must be <Lib>:<Name> (got {stock!r})"))
            elif d is None:
                items.append((kind, "FAIL", "no KiCad stock footprint directory: give --kicad-footprints or set "
                                            "KICAD_FOOTPRINT_DIR (the kicad/kicad image has /usr/share/kicad/footprints)"))
            elif not src.is_file():
                items.append((kind, "FAIL", f"not in the stock library: {src}"))
            else:
                items.append((kind, "PLACEHOLDER", f"KiCad stock {stock} -> {dst}"))
                copies.append((src, dst))
            continue
        if kind == "footprint" and len(found) > 1:
            pick = pick_mod(found)
            found = [pick] if pick else found
        rel = lambda p: str(p.relative_to(root))
        if len(found) == 1:
            items.append((kind, "OK", f"{rel(found[0])} -> {dst}"))
            copies.append((found[0], dst))
        elif not found and kind == "step":
            items.append((kind, "UNSURE", f"no STEP in docs/vendor/{value}/: step = \"none\", open item"))
        elif not found:
            items.append((kind, "FAIL", f"missing: no {suffixes[0]} under docs/vendor/{value}/"))
        else:
            items.append((kind, "FAIL", "ambiguous: " + ", ".join(rel(p) for p in found)))
    return items, copies


def scaffold(root, mfr, value, url=None, quick=False, stock=None, kicad_dir=None):
    """Create the scaffold. Returns (exit code, output lines)."""
    root = Path(root)
    items, copies = plan(root, mfr, value, url, stock, kicad_dir)
    pins, extra = PIN_TEMPLATE, ""
    if quick:
        extra += "quick           = true   # DRAFT import (docs/spec/labels.md); remove only when fully extracted\n"
    if stock:
        extra += f'footprint_source = "kicad-stock:{stock}"   # PLACEHOLDER until a [land] map verifies it\n'
    sym = next((src for src, dst in copies if dst.endswith(".kicad_sym")), None)
    if quick and sym and not any(s == "FAIL" for _, s, _ in items):
        pins, (ok, unsure, fail) = pin_skeleton(sym)
        status = "FAIL" if fail else "UNSURE" if unsure else "OK"
        items.append(("pins", status, f"{ok} OK, {unsure} UNSURE, {fail} FAIL from the symbol; fill function and cite "
                                      f"from the DS pin table (pins_from_sym --datasheet-index checks names)"))
    if not any(s == "FAIL" for _, s, _ in items):
        dest = root / "components" / mfr / value
        has_step = any(d.endswith(".step") for _, d in copies)
        try:
            dest.mkdir(parents=True)
            (dest / "pcb.toml").write_text("")
            (dest / "equations.toml").write_text(EQUATIONS_HEADER)
            (dest / "component.toml").write_text(TEMPLATE.format(value=value, url=url, extra=extra, pins=pins,
                                                                  step=f"{value}.step" if has_step else "none"))
            for src, name in copies:
                shutil.copyfile(src, dest / name)
        except OSError as e:
            shutil.rmtree(dest, ignore_errors=True)
            items.append(("write", "FAIL", str(e)))
        else:
            items.append(("component.toml", "OK", "template, empty values (rejected by lib.check until filled)"))
            items.append(("pcb.toml", "OK", "empty"))
            items.append(("equations.toml", "OK", "header only (no records; `tools/equations.py new <Value>:<fn>`)"))
    counts = {s: sum(1 for _, t, _ in items if t == s) for s in ("OK", "UNSURE", "PLACEHOLDER", "FAIL")}
    lines = [f"{i} | {s} | {r}" for i, s, r in sorted(items)]
    ph = f", {counts['PLACEHOLDER']} PLACEHOLDER" if counts["PLACEHOLDER"] else ""
    lines.append(f"scaffold {mfr}/{value}: {counts['OK']} OK, {counts['UNSURE']} UNSURE{ph}, {counts['FAIL']} FAIL")
    return (1 if counts["FAIL"] else 0), lines


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("mfr")
    ap.add_argument("value")
    ap.add_argument("--datasheet-url", help="vendor http(s) URL of the datasheet PDF (required; recorded, not fetched)")
    ap.add_argument("--root", default=Path(__file__).resolve().parent.parent)
    ap.add_argument("--quick", action="store_true", help="DRAFT import: quick = true and a pin skeleton from the symbol")
    ap.add_argument("--stock-footprint", metavar="LIB:NAME", help="KiCad stock footprint instead of docs/vendor")
    ap.add_argument("--kicad-footprints", metavar="DIR", help="KiCad stock footprint directory")
    a = ap.parse_args(argv)
    rc, lines = scaffold(Path(a.root).resolve(), a.mfr, a.value, a.datasheet_url, a.quick, a.stock_footprint,
                         a.kicad_footprints)
    print("\n".join(lines))
    return rc


if __name__ == "__main__":
    sys.exit(main())
