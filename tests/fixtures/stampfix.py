"""Test helpers: put fixture stamps where the library reads them (review/<Mfr>/<Value>/, docs/spec/review.md "Stamp
files"). Fixtures are written with inline `verified` lines for readability; relocate() moves them out with the
migration code (tools/migrate_stamps.py), the same path a real repo took."""

import re
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
from lib import stamps as S  # noqa: E402
import migrate_stamps as M  # noqa: E402


def relocate(root):
    """Move every inline `verified` of root/components/*/* into stamp files (merged with what is there)."""
    rc, out = M.migrate(Path(root))
    if rc:
        raise AssertionError("relocate: " + "; ".join(out))
    return out


def put(folder, key, line):
    """Stamp one row of a component dir with a stamp line: a human line goes to stamps/<login>.toml (any earlier entry of
    that key in any stamp file or machine.toml removed), any other to machine.toml."""
    remove(folder, key)
    rdir = S.review_dir(folder)
    m = M.HUMAN.match(line)
    if m:
        S.write_stamps(rdir / S.STAMPS / f"{m[1]}.toml", {key: (m[4], m[2], False)})
    elif line.startswith("human:"):
        raise ValueError(f"a malformed human stamp has no stamp-file form: {line!r}")
    else:
        M.write_machine(rdir, {key: line}, {key: (M.current_hashes(folder).get(key) or "0" * 12)[:12]})


def remove(folder, key):
    """Remove every stamp of one row (all stamp files and machine.toml)."""
    rdir = S.review_dir(folder)
    for f in S.stamp_files(folder):
        doc = tomllib.loads(f.read_text())
        if key in (doc.get("stamp") or {}):
            rest = {k: (e["hash"], e["date"], False) for k, e in doc["stamp"].items() if k != key}
            f.unlink()
            if rest or doc.get("revoke"):
                S.write_stamps(f, rest)
    mf = rdir / S.MACHINE
    if mf.is_file():
        rows, hashes = M._machine(mf)
        rows.pop(key, None)
        mf.unlink()
        if rows:
            M.write_machine(rdir, rows, {k: h for k, h in hashes.items() if k in rows})


def raw_entry(folder, login, text):
    """Write stamps/<login>.toml with exactly this text (for malformed-entry tests)."""
    f = S.review_dir(folder) / S.STAMPS / f"{login}.toml"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(text)
    return f


def no_verified(text):
    """component.toml text without its `verified` lines (what relocate leaves)."""
    return M.strip(text)[0]


def strip_inline(text):
    return re.sub(r"\n\s*verified\s*=.*", "", text)
