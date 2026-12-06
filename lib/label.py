"""Maturity labels v1 (docs/spec/labels.md): computed, never typed.

Two labels per output: design maturity (DRAFT < CHECKED < REVIEWED) and footprint state (VERIFIED, DIFF, PLACEHOLDER,
UNCHECKED). One generator: a part's label comes from its files (component.toml, review ledger, footprint, lib.check);
a composite's label (an analysis, a block) comes from the rows it read (lib.component.read_rows) plus the facts its
caller adds (stale report, unmerged dependency, glue parts, unstamped formulas, unchecked requirements). A composite is
never higher than its lowest input.

  python3 -m lib.label [Value ...] [--all] [--json]     one line per part; exit 0 (labels are not failures)
With $AGENTEDA_STAMPS_FROM (a tree of Parts `main`, $AGENTEDA_STAMPS_SHA its commit) human stamps are read there, rows
from this checkout (lib.stamps.use_source); --json gives each label its `stamp_source`.
Stdlib only.
"""

import argparse
import json
import os
import sys
from pathlib import Path

from . import land, review_status, stamps
from .component import ROOT, _read_toml

DRAFT, CHECKED, REVIEWED = "DRAFT", "CHECKED", "REVIEWED"
ORDER = (DRAFT, CHECKED, REVIEWED)
FP_ORDER = (land.DIFF, land.UNCHECKED, land.PLACEHOLDER, land.VERIFIED)  # shown worst first
SCHEMA = "agenteda.label/1"


def lowest(labels):
    """The lowest maturity among labels (DRAFT for none)."""
    return min(labels, key=ORDER.index) if labels else DRAFT


def text_rows(params):
    """Keys of rows whose number came from a PDF text layer, not a page image (`source = "text"`)."""
    return sorted(k for k, t in params.items() if isinstance(t, dict) and t.get("source") == "text")


def check_errors(folder):
    """lib.check ERRORs for one part directory (the machine gates; known findings excluded)."""
    from .check import check_component  # lib.check imports matplotlib-free modules only, but it is heavy: lazy
    return [m for lvl, m in check_component(folder) if lvl == "ERROR"]


def part_label(folder, root=ROOT, local_pdf=False, gates=True):
    """Label of one part directory: dict with schema, value, dir, maturity, footprint, footprint_findings, counts and
    reasons (why it is not one level higher). gates=False skips lib.check (a caller that ran it already)."""
    folder = Path(folder)
    data = _read_toml(folder / "component.toml") or {}
    part, params = data.get("part") or {}, data.get("param") or {}
    fp, fp_findings = land.check(folder, data)
    r = review_status.review(folder, root, local_pdf=local_pdf)
    errors = check_errors(folder) if gates else []
    texts = text_rows(params)
    draft = []
    if part.get("quick"):
        draft.append("quick import: not fully extracted")
    if texts:
        draft.append(f"{len(texts)} text-derived rows")
    if fp != land.VERIFIED:
        draft.append(f"footprint {fp}")
    if errors:
        draft.append(f"{len(errors)} lib.check errors")
    unstamped = r["n"] - r["k"]
    if draft:
        maturity, reasons = DRAFT, draft
    elif r["released"]:
        maturity, reasons = REVIEWED, []
    else:
        maturity, reasons = CHECKED, [f"{unstamped} unstamped rows that matter"]
    return {"schema": SCHEMA, "value": folder.name, "dir": str(folder.relative_to(root)) if folder.is_relative_to(root)
            else str(folder), "maturity": maturity, "footprint": fp, "footprint_findings": fp_findings,
            "counts": {"rows_matter": r["n"], "rows_checked": r["k"], "unstamped_rows": unstamped,
                       "text_rows": len(texts), "check_errors": len(errors), "quick": bool(part.get("quick"))},
            "reasons": reasons}


def fp_text(states):
    """'fp VERIFIED' when every part is, else 'fp 2 DIFF, 1 UNCHECKED' (worst first)."""
    states = list(states)
    if not states:
        return "fp none"
    bad = [s for s in FP_ORDER if s != land.VERIFIED and s in states]
    if not bad:
        return "fp VERIFIED"
    if len(states) == 1:
        return f"fp {states[0]}"
    return "fp " + ", ".join(f"{states.count(s)} {s}" for s in bad)


def line(lab):
    """The one-line label: 'DRAFT · fp 2 DIFF · 4 draft parts · 210 unstamped rows · ...' (zero counts left out)."""
    c = lab["counts"]
    parts = [lab["maturity"], fp_text(lab.get("footprints") or [lab["footprint"]])]
    for key, word in (("draft_parts", "draft parts"), ("text_rows", "text-derived rows"),
                      ("unstamped_rows", "unstamped rows"), ("unstamped_formulas", "unstamped formulas"),
                      ("check_errors", "check errors")):
        if c.get(key):
            parts.append(f"{c[key]} {word}")
    if c.get("reqs"):
        parts.append(f"{c.get('reqs_unchecked', 0)} of {c['reqs']} reqs UNCHECKED")
    for extra in lab.get("extra_draft", []):
        parts.append(extra)
    return " · ".join(parts)


def composite(rows, root=ROOT, unstamped_formulas=0, extra_draft=(), local_pdf=False, gates=True):
    """Label of an analysis or block from the rows it read (lib.component.read_rows()). extra_draft: the caller's own
    DRAFT reasons (stale report, unmerged dependency, glue part that is not a library part). unstamped_formulas: equation
    records the analysis calls that lack a current human stamp; any keeps it below REVIEWED."""
    dirs = sorted({e["dir"] for e in rows.values() if e.get("dir")})
    parts = {d: part_label(Path(d), root, local_pdf=local_pdf, gates=gates) for d in dirs}
    used_text = sorted(k for k, e in rows.items() if e.get("dir") and e.get("review_key")
                       and (_read_toml(Path(e["dir"]) / "component.toml") or {}).get("param", {})
                       .get(e["review_key"], {}).get("source") == "text")
    unstamped = sorted(k for k, e in rows.items() if e.get("reason") and e["reason"] != "machine export-check")
    draft_parts = sorted(p["value"] for p in parts.values()
                         if p["counts"]["quick"] or p["footprint"] != land.VERIFIED or p["counts"]["check_errors"])
    fps = [p["footprint"] for p in parts.values()]
    reasons = list(extra_draft)
    if draft_parts:
        reasons.append(f"{len(draft_parts)} draft parts")
    if used_text:
        reasons.append(f"{len(used_text)} text-derived rows used")
    if reasons:
        maturity = DRAFT
    elif unstamped or unstamped_formulas:
        maturity = CHECKED
        reasons = [f"{len(unstamped)} unstamped rows", f"{unstamped_formulas} unstamped formulas"]
    else:
        maturity = REVIEWED
    return {"schema": SCHEMA, "maturity": maturity, "footprints": fps,
            "footprint": fps and min(fps, key=FP_ORDER.index) or land.UNCHECKED,
            "counts": {"parts": len(parts), "draft_parts": len(draft_parts), "text_rows": len(used_text),
                       "unstamped_rows": len(unstamped), "unstamped_formulas": unstamped_formulas},
            "extra_draft": list(extra_draft), "reasons": reasons, "draft_parts": draft_parts,
            "unstamped": unstamped, "parts": {p["value"]: {k: p[k] for k in ("maturity", "footprint", "reasons")}
                                              for p in parts.values()}}


def part_dirs(root=ROOT):
    return sorted(p.parent for p in Path(root).glob("components/*/*/component.toml"))


def main(argv=None, root=ROOT):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("values", nargs="*")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    was = stamps._source
    try:  # the source holds only for this run: an in-process caller after it reads the checkout again
        return _main(ap, a, root)
    finally:
        stamps._source = was


def _main(ap, a, root):
    src = stamps.use_source()  # $AGENTEDA_STAMPS_FROM: stamps from Parts main (docs/spec/stamps.md "Stamp source")
    if os.environ.get(stamps.ENV) and src["from"] == "checkout":
        print(f"WARN: {stamps.ENV} has no review/ tree; stamps read from this checkout", file=sys.stderr)
    dirs = part_dirs(root)
    if not a.all:
        if not a.values:
            ap.error("name a part or use --all")
        dirs = [d for d in dirs if d.name in set(a.values)]
        missing = sorted(set(a.values) - {d.name for d in dirs})
        if missing:
            print("unknown part: " + ", ".join(missing), file=sys.stderr)
            return 2
    labs = [{**part_label(d, root), "stamp_source": src} for d in dirs]
    if a.json:
        print(json.dumps(labs, indent=2))
    else:
        for lab in labs:
            why = f"  ({'; '.join(lab['reasons'])})" if lab["reasons"] else ""
            print(f"{lab['value']}: {line(lab)}{why}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
