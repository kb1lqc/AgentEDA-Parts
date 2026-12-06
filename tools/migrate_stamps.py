#!/usr/bin/env python3
"""Move review state out of the `pcb` packages, once per repo (docs/spec/stamps.md; AgentEDA
docs/workspace.md rules 3, 4 and 6).

Usage (repo root):
  python3 tools/migrate_stamps.py [--root R] [--dry-run]
  python3 tools/migrate_stamps.py --snapshot FILE [--root R]

Per component dir:
  - every `verified = "human:<login> <date> ... row|pins <hash12>"` in component.toml ([param.<key>], [pinout]) and
    variants.toml ([variant."V".param.<key>]) becomes an entry of review/<Mfr>/<Value>/stamps/<login>.toml
    (hash = <hash12>, date); an earlier `page-image ds_review <pdf12>` part is dropped (it was not read);
  - any other `verified` (a machine stamp: sonnet-audit, ...) becomes `[row."<key>"] verified` of
    review/<Mfr>/<Value>/machine.toml;
  - the `verified` lines are removed (a [pinout] table left empty goes too); the parsed TOML is otherwise unchanged
    (checked before writing);
  - components/<Mfr>/<Value>/review/review.toml and export_check.toml move to review/<Mfr>/<Value>/ (`git mv`);
  - each machine stamp gets `hash`: the ledger's stamp_hash[:12] for its row (pin_machine; --pin-machine runs only this
    step, for a repo migrated before the ledger stopped holding stamps). It must run before the regeneration, which
    drops stamp fields from the ledger.
A malformed `human:` stamp is refused (nothing is written); fix it first. Then run
`python3 tools/verify.py --regen --all` (ledgers and READMEs). --snapshot writes every part's label, counts and checked
rows as JSON, so the labels before and after can be compared (tests/test_migrate_stamps.py; the PR's evidence).
Exit 0 = done (or nothing to do), 1 = refused.
"""

import argparse
import json
import os
import re
import subprocess
import sys
import tomllib
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from lib import stamps  # noqa: E402
from lib.component import GITHUB_LOGIN  # noqa: E402

HUMAN = re.compile(rf"^human:({GITHUB_LOGIN}) (\d{{4}}-\d{{2}}-\d{{2}}) (?:page-image \S+ [0-9a-f]{{12}} )?(row|pins) ([0-9a-f]{{12}})\Z")
VERIFIED = re.compile(r"^\s*verified\s*=")
HEAD = re.compile(r"^\s*\[([^\[\]]+)\]\s*(?:#.*)?$")


def _key_of(header):
    """Stamp key of a TOML table header: param.<k> -> k, pinout -> pinout, variant."V".param.<k> -> variant.V.k."""
    h = header.strip()
    if h.startswith("param."):
        return h[len("param."):].strip('"')
    if h == "pinout":
        return "pinout"
    m = re.match(r'^variant\.(?:"([^"]+)"|([^.]+))\.param\.(.+)$', h)
    if m:
        return f"variant.{m[1] or m[2]}.{m[3].strip(chr(34))}"
    return None


def strip(text):
    """(text without the `verified` lines of stampable tables, {key: (stamp, approved mark?)})."""
    lines, out, found, key = text.split("\n"), [], {}, None
    for ln in lines:
        m = HEAD.match(ln)
        if m:
            key = _key_of(m[1])
        if key and VERIFIED.match(ln):
            val = tomllib.loads(ln.strip())["verified"]
            found[key] = (val, stamps.MARK.lstrip("# ") in ln)
            continue
        out.append(ln)
    new = "\n".join(out)
    new = re.sub(r"\n\[pinout\]\s*\n(?=\[|\Z)", "\n", new)  # an empty [pinout] table goes too
    new = re.sub(r"\n{3,}", "\n\n", new).rstrip("\n") + "\n" if new.strip() else new
    return new, found


def _no_verified(doc):
    if isinstance(doc, dict):
        return {k: _no_verified(v) for k, v in doc.items() if k != "verified"}
    if isinstance(doc, list):
        return [_no_verified(v) for v in doc]
    return doc


def plan_part(folder):
    """{"files": {path: new text}, "stamps": {login: {key: (h12, date, mark)}}, "machine": {key: line}, "moves": [...]}
    for one component dir; ValueError when a human stamp is malformed or the edit would change more than the stamps."""
    folder = Path(folder)
    plan = {"files": {}, "stamps": {}, "machine": {}, "moves": []}
    for name in ("component.toml", "variants.toml"):
        f = folder / name
        if not f.is_file():
            continue
        text = f.read_text(encoding="utf-8")
        new, found = strip(text)
        if not found:
            continue
        old_doc, new_doc = tomllib.loads(text), tomllib.loads(new)
        cleaned = _no_verified(old_doc)
        if isinstance(cleaned.get("pinout"), dict) and not cleaned["pinout"]:
            cleaned.pop("pinout")
        if cleaned != new_doc:
            raise ValueError(f"{f}: removing the verified lines would change more than the stamps")
        for key, (val, mark) in found.items():
            if val.startswith("human:"):
                m = HUMAN.match(val)
                if not m or (m[3] == "pins") != (key == "pinout"):
                    raise ValueError(f"{f} [{key}]: malformed human stamp {val!r}; fix it before migrating")
                plan["stamps"].setdefault(m[1], {})[key] = (m[4], m[2], mark)
            else:
                plan["machine"][key] = val
        plan["files"][f] = new
    old = stamps.legacy_dir(folder)
    rdir = stamps.review_dir(folder)
    if old != rdir:
        for name in (stamps.LEDGER, stamps.EXPORT):
            if (old / name).is_file():
                plan["moves"].append((old / name, rdir / name))
    return plan


def machine_text(rows, hashes=None):
    """machine.toml text: rows {key: line}, hashes {key: hash12} (written when known)."""
    hashes = hashes or {}
    text = ("# Machine stamps (docs/spec/stamps.md): never a human check. Moved out of the package by "
            "tools/migrate_stamps.py.\n")
    for k in sorted(rows):
        text += f'\n[row."{k}"]\nverified = {json.dumps(rows[k])}\n'
        if hashes.get(k):
            text += f'hash = "{hashes[k]}"\n'
    tomllib.loads(text)
    return text


def _machine(f):
    """({key: line}, {key: hash12}) of a machine.toml ({} and {} when absent)."""
    if not Path(f).is_file():
        return {}, {}
    rows = tomllib.loads(Path(f).read_text(encoding="utf-8")).get("row") or {}
    return ({k: e["verified"] for k, e in rows.items() if isinstance(e, dict) and "verified" in e},
            {k: e["hash"] for k, e in rows.items() if isinstance(e, dict) and isinstance(e.get("hash"), str)})


def write_machine(rdir, rows, pins=None):
    """Merge {key: line} into review/<Mfr>/<Value>/machine.toml (a key there is replaced; its hash dropped unless pins
    {key: hash12} gives one)."""
    f = Path(rdir) / stamps.MACHINE
    old, hashes = _machine(f)
    f.parent.mkdir(parents=True, exist_ok=True)
    keep = {k: h for k, h in hashes.items() if k not in rows}
    f.write_text(machine_text({**old, **rows}, {**keep, **(pins or {})}), encoding="utf-8")


def current_hashes(folder):
    """{key: row hash} of a component dir now: [param] rows, variants.toml overrides and `pinout`."""
    from lib.component import override_rows, pinout_hash, row_hash, variants_of
    data = tomllib.loads((Path(folder) / "component.toml").read_text(encoding="utf-8")) \
        if (Path(folder) / "component.toml").is_file() else {}
    params = data.get("param") or {}
    out = {k: row_hash(t) for k, t in params.items() if isinstance(t, dict)}
    if variants_of(folder):
        out.update({k: row_hash(m) for k, (m, _o) in override_rows(folder, params).items()})
    if data.get("pin"):
        out["pinout"] = pinout_hash(data["pin"])
    return out


def pin_machine(root, dry_run=False):
    """(exit code, printed lines): give every machine stamp without `hash` the ledger's stamp_hash[:12] for its row (the
    hash it was made on); when no ledger pins it (a new machine stamp, or no ledger yet), the row's current hash, as a
    ledger run pinned a new stamp. Refused, nothing written, for a key that is no row of the part."""
    root = Path(root)
    plans, bad = {}, []
    for f in sorted(root.glob(f"{stamps.REVIEW}/*/*/{stamps.MACHINE}")):
        rows, hashes = _machine(f)
        led = tomllib.loads((f.parent / stamps.LEDGER).read_text(encoding="utf-8")) \
            if (f.parent / stamps.LEDGER).is_file() else {}
        now = current_hashes(root / "components" / f.parent.relative_to(root / stamps.REVIEW))
        add = {}
        for k in sorted(set(rows) - set(hashes)):
            r = led.get("pinout") if k == "pinout" else (led.get("row") or {}).get(k)
            h = (r.get("stamp_hash") if isinstance(r, dict) else None) or now.get(k)
            if isinstance(h, str) and re.fullmatch(r"[0-9a-f]{12,64}", h):
                add[k] = h[:12]
            else:
                bad.append(f"refused: {f.relative_to(root)} [row.{k}]: no such row in the part (nothing to pin)")
        if add:
            plans[f] = (rows, {**hashes, **add})
    if bad:
        return 1, bad + ["nothing written"]
    for f, (rows, hashes) in plans.items():
        if not dry_run:
            f.write_text(machine_text(rows, hashes), encoding="utf-8")
    n = sum(len(h) for _r, h in plans.values())
    return 0, [f"{'would pin' if dry_run else 'pinned'} machine stamps in {len(plans)} part(s) ({n} entries)"]


def git_mv(root, src, dst):
    dst.parent.mkdir(parents=True, exist_ok=True)
    r = subprocess.run(["git", "-C", str(root), "mv", str(src), str(dst)], capture_output=True, text=True)
    if r.returncode:  # not tracked (a fixture without git): a plain move
        os.replace(src, dst)


def migrate(root, dry_run=False):
    """(exit code, printed lines)."""
    root = Path(root)
    dirs = sorted(p.parent for p in root.glob("components/*/*/component.toml"))
    plans, bad = {}, []
    for d in dirs:
        try:
            plans[d] = plan_part(d)
        except (ValueError, tomllib.TOMLDecodeError) as e:
            bad.append(f"refused: {e}")
    if bad:
        return 1, bad + ["nothing written"]
    out = []
    n_h = n_m = n_mv = 0
    for d, p in plans.items():
        if not (p["files"] or p["moves"]):
            continue
        n_h += sum(len(v) for v in p["stamps"].values())
        n_m += len(p["machine"])
        n_mv += len(p["moves"])
        out.append(f"{d.relative_to(root)}: {sum(len(v) for v in p['stamps'].values())} human stamp(s) "
                   f"({', '.join(sorted(p['stamps'])) or 'none'}), {len(p['machine'])} machine, {len(p['moves'])} file(s) moved")
        if dry_run:
            continue
        rdir = stamps.review_dir(d)
        for src, dst in p["moves"]:
            git_mv(root, src, dst)
        old = stamps.legacy_dir(d)
        if old.is_dir() and not any(old.rglob("*")):
            old.rmdir()
        for login, entries in p["stamps"].items():
            stamps.write_stamps(rdir / stamps.STAMPS / f"{login}.toml", entries)
        if p["machine"]:
            write_machine(rdir, p["machine"])
        for f, text in p["files"].items():
            f.write_text(text, encoding="utf-8")
    out.append(f"{'would move' if dry_run else 'moved'}: {n_h} human stamp(s), {n_m} machine stamp(s), {n_mv} review "
               f"record(s)")
    if not dry_run:
        rc, more = pin_machine(root)
        out += more
        if rc:
            return rc, out
        out.append("next: python3 tools/verify.py --regen --all")
    return 0, out


def snapshot(root):
    """{value: {maturity, counts, checked}} for every part: the labels a migration must leave unchanged."""
    from lib import label, review_status
    root = Path(root)
    out = {}
    for d in sorted(p.parent for p in root.glob("components/*/*/component.toml")):
        lab = label.part_label(d, root, gates=False)
        r = review_status.review(d, root, local_pdf=False)
        out[d.name] = {"maturity": lab["maturity"], "counts": lab["counts"], "k": r["k"], "n": r["n"],
                       "checked": sorted(review_status.checked_rows(d, local_pdf=False))}
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(prog="tools/migrate_stamps.py", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", default=Path(__file__).resolve().parent.parent)
    ap.add_argument("--dry-run", action="store_true", help="print what would move; write nothing")
    ap.add_argument("--snapshot", metavar="FILE", help="write every part's label and checked rows as JSON, then exit")
    ap.add_argument("--pin-machine", action="store_true", help="only give machine stamps the hash their ledger row pins")
    a = ap.parse_args(argv)
    if a.snapshot:
        Path(a.snapshot).write_text(json.dumps(snapshot(a.root), indent=1, sort_keys=True) + "\n")
        print(f"snapshot: {a.snapshot}")
        return 0
    rc, lines = pin_machine(a.root, a.dry_run) if a.pin_machine else migrate(a.root, a.dry_run)
    print("\n".join(lines))
    return rc


if __name__ == "__main__":
    sys.exit(main())
