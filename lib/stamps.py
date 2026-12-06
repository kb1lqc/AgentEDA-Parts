"""Review state kept outside the `pcb` package (docs/spec/stamps.md). Stdlib only.

A component's review state lives at `<repo>/review/<Mfr>/<Value>/`, never in `components/<Mfr>/<Value>/`, so a stamp
changes no package and asks `pcb publish` for no tag:
  review.toml          the ledger (written by tools/ds_review.py): row hashes and cite pages, never a stamp or a
                       stamp-derived state (ledger() lays those in when read)
  export_check.toml    a capacitor series' export record (lib.catalog)
  machine.toml         machine stamps (`[row."<key>"] verified = "<who> <date> <method>"`, `hash` = the row's hash, 12
                       hex), never a human check
  stamps/<login>.toml  one file per person: `[stamp."<key>"]` hash (the row's hash, 12 hex) and date (YYYY-MM-DD);
                       `[revoke."<key>"]` target ("<login> <hash12>") and reason
<key> is a [param] key, `pinout`, or `variant.<V>.<key>`. A stamp is read back as the line the ledger and lib have always
compared: `human:<login> <date> row <hash12>` (`pins <hash12>` for the pinout). A stamp PR changes only stamp files: no
committed file holds anything a stamp decides.
"""

import re
import tomllib
from pathlib import Path

REVIEW = "review"
STAMPS = "stamps"
MACHINE = "machine.toml"
LEDGER = "review.toml"
EXPORT = "export_check.toml"
FILES = (LEDGER, EXPORT, MACHINE)  # with stamps/*.toml, the only files under review/<Mfr>/<Value>/
DERIVED = ("stamp", "stamp_hash", "baseline", "stamped_toml")  # what a stamp decides: never in the committed ledger
STATIC = ("REFERENCE", "NOT_COVERED")  # the only states the committed ledger holds (the component files decide them)
LOGIN = r"[A-Za-z0-9](?:[A-Za-z0-9]|-(?=[A-Za-z0-9])){0,38}"  # lib.component.GITHUB_LOGIN
LOGIN_RE = re.compile(rf"^{LOGIN}\Z")
HASH_RE = re.compile(r"^[0-9a-f]{12}\Z")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}\Z")
VERSION_RE = re.compile(r"^\d+\.\d+\.\d+\Z")  # a `pcb` cache version dir
TARGET_RE = re.compile(rf"^({LOGIN}) ([0-9a-f]{{12}})\Z")
MARK = "# stamped via Claude Code, approved by the person at its permission prompt"


def repo_root(folder):
    """The repo holding a component dir: the parent of the nearest `components/` above it (None if there is none)."""
    return next((d.parent for d in Path(folder).absolute().parents if d.name == "components"), None)


def review_dir(folder):
    """`<repo>/review/<Mfr>/<Value>/` of a component dir `<repo>/components/<Mfr>/<Value>/`; `<folder>/review/` for a
    dir outside a `components/` tree (no repo to hold it)."""
    folder = Path(folder).absolute()  # not resolve(): keep the caller's spelling of the path (relative_to works)
    root = repo_root(folder)
    if root is None:
        return folder / REVIEW
    rel = folder.relative_to(root / "components")
    return root / REVIEW / (rel.parent if pcb_cached(folder) else rel)


def pcb_cached(folder):
    """True for a `pcb` cache copy of a tagged part, `<...>/components/<Mfr>/<Value>/<X.Y.Z>/` holding component.toml
    (docs/spec/stamps.md, "Stamp source"). Its review dir is `review/<Mfr>/<Value>/`; the cache holds only the package,
    so its stamps and machine stamps come from the use_source() tree."""
    folder = Path(folder).absolute()
    root = repo_root(folder)
    if root is None:
        return False
    parts = folder.relative_to(root / "components").parts
    return len(parts) == 3 and bool(VERSION_RE.match(parts[2])) and (folder / "component.toml").is_file()


def source_file(folder, name):
    """A review file (MACHINE, LEDGER, EXPORT) to read: the use_source() tree's for a pcb cache copy, else the
    checkout's. Readers only; writers and lib.check use review_dir (the checkout)."""
    d = review_dir(folder)
    if _source and pcb_cached(folder):
        d = _source[0] / d.relative_to(repo_root(folder))
    return d / name


def legacy_dir(folder):
    """The pre-T1 review dir inside the package (`components/<Mfr>/<Value>/review/`): lib.check fails while it exists."""
    return Path(folder) / REVIEW


def _toml(f):
    try:
        with open(f, "rb") as fh:
            return tomllib.load(fh)
    except (OSError, tomllib.TOMLDecodeError):
        return None


ENV = "AGENTEDA_STAMPS_FROM"  # a tree holding review/<Mfr>/<Value>/stamps/: Parts `main`, fetched by agenteda
ENV_SHA = "AGENTEDA_STAMPS_SHA"  # that tree's commit
_source = None  # (root, sha) while use_source() is on: human stamp files are read there, rows from the checkout


def use_source(root=None, sha=None):
    """Read human stamp files from root/review/<Mfr>/<Value>/stamps/ instead of the checkout's (AgentEDA
    docs/workspace.md rule 8: labels read stamps from `main`; a stamp counts only if its hash is the row's here). root
    None: $AGENTEDA_STAMPS_FROM and $AGENTEDA_STAMPS_SHA; unset, or not a dir with review/, reads the checkout. Opt-in:
    only lib.label calls it; writers and CI checks always read the checkout. Returns source()."""
    global _source
    import os
    if root is None:
        root, sha = os.environ.get(ENV) or None, os.environ.get(ENV_SHA) or sha
    _source = (Path(root), sha or "") if root and (Path(root) / REVIEW).is_dir() else None
    return source()


def source():
    """{"from": "main" | "checkout", "sha": commit or ""}: where human stamp files are read."""
    return {"from": "main", "sha": _source[1]} if _source else {"from": "checkout", "sha": ""}


def stamp_files(folder, own=False):
    """Sorted stamps/<login>.toml files of a component: from the use_source() tree when on (own=True: always the
    checkout's, for lib.check of the files themselves)."""
    d = review_dir(folder) / STAMPS
    root = repo_root(folder)
    if _source and not own and root is not None:
        d = _source[0] / review_dir(folder).relative_to(root) / STAMPS
    return sorted(d.glob("*.toml")) if d.is_dir() else []


def read(folder):
    """(stamps, revokes, machine): stamps {key: [(login, date, hash12)]} of well-formed entries, revokes {(key, login,
    hash12)}, machine {key: line}. Malformed files and entries are skipped here; lib.check reports them (problems())."""
    stamps, revokes = {}, set()
    for f in stamp_files(folder):
        login = f.stem
        doc = _toml(f)
        if not LOGIN_RE.match(login) or doc is None:
            continue
        for key, e in (doc.get("stamp") or {}).items():
            if isinstance(e, dict) and set(e) == {"hash", "date"} and HASH_RE.match(str(e["hash"])) \
                    and DATE_RE.match(str(e["date"])):
                stamps.setdefault(key, []).append((login, e["date"], e["hash"]))
        for key, e in (doc.get("revoke") or {}).items():
            m = TARGET_RE.match(str(e.get("target", ""))) if isinstance(e, dict) and str(e.get("reason") or "").strip() \
                else None  # a revoke without a reason revokes nothing (lib.check fails it)
            if m:
                revokes.add((key, m[1].casefold(), m[2]))
    mach = _toml(source_file(folder, MACHINE)) or {}
    machine = {k: e["verified"] for k, e in (mach.get("row") or {}).items()
               if isinstance(e, dict) and isinstance(e.get("verified"), str)}
    return stamps, revokes, machine


def line(login, date, h12, key):
    """The stamp line the ledger compares: `human:<login> <date> row|pins <hash12>`."""
    return f"human:{login} {date} {'pins' if key == 'pinout' else 'row'} {h12}"


def lines(folder, current=None):
    """{key: stamp line} of a component. Per key, of the stamps nobody revoked: one whose hash is the row's current hash
    (current: {key: full or 12-hex hash}), the latest by date then login; else the latest (the ledger then says STALE);
    else the machine line. Any one current human stamp counts (docs/spec/stamps.md)."""
    stamps, revokes, machine = read(folder)
    current = current or {}
    out = dict(machine)
    for key, found in stamps.items():
        live = [s for s in found if (key, s[0].casefold(), s[2]) not in revokes]
        if not live:
            continue
        h = (current.get(key) or "")[:12]
        pick = max([s for s in live if s[2] == h] or live, key=lambda s: (s[1], s[0]))
        out[key] = line(*pick, key)
    return out


def who_stamped(folder):
    """{key: [(login, date, hash12, revoked)]}: every stamp entry, for the review page and `agenteda review`."""
    stamps, revokes, _ = read(folder)
    return {k: [(lg, d, h, (k, lg.casefold(), h) in revokes) for lg, d, h in v] for k, v in stamps.items()}


def pins(folder):
    """{key: hash12} a row's stamp line does not carry: the machine stamp's `hash` (machine.toml), else, for a key whose
    every human stamp is revoked, the latest revoked hash (the row was checked once: UNVERIFIED, not NEW)."""
    stamps, revokes, machine = read(folder)
    out = {}
    for key, found in stamps.items():
        gone = [s for s in found if (key, s[0].casefold(), s[2]) in revokes]
        if gone and len(gone) == len(found):
            out[key] = max(gone, key=lambda s: (s[1], s[0]))[2]
    mach = _toml(source_file(folder, MACHINE)) or {}
    for k, e in (mach.get("row") or {}).items():
        if k in machine and isinstance(e.get("hash"), str) and HASH_RE.match(e["hash"]):
            out[k] = e["hash"]
    return out


HUMAN_H12 = re.compile(r"^human:\S+ \S+ (?:row|pins) ([0-9a-f]{12})$")


def state_fields(h, key, stamp, pin=""):
    """{stamp, stamp_hash, state} of one ledger row or the pinout: h = its current hash, stamp = the line lines() gives
    (or ""), pin = pins()[key]. The stamp's own hash pins a human stamp; the state rule is lib.component.ledger_state_of."""
    from .component import ledger_state_of  # lazy: lib.component imports this module
    m = HUMAN_H12.match(stamp or "")
    sh = m[1] if m else (pin or "")
    return {"stamp": stamp or "", "stamp_hash": sh, "state": ledger_state_of(h, stamp or "", sh, key == "pinout")}


def ledger(folder, led=None):
    """review/<Mfr>/<Value>/review.toml parsed (or led, an already parsed copy), with `stamp`, `stamp_hash` and `state`
    laid into every row and the pinout from the stamp files, as of their current hashes ({} when there is no ledger).
    REFERENCE and NOT_COVERED rows keep their committed state. Every reader of ledger states reads through here."""
    if led is None:
        led = _toml(source_file(folder, LEDGER)) or {}
    rows = led.get("row") if isinstance(led.get("row"), dict) else {}
    pin = led.get("pinout") if isinstance(led.get("pinout"), dict) else None
    items = [(k, r) for k, r in rows.items() if isinstance(r, dict)] + ([("pinout", pin)] if pin else [])
    got = lines(folder, {k: str(r.get("hash") or "") for k, r in items})
    pinned = pins(folder)
    for k, r in items:
        if r.get("state") in STATIC:
            continue
        r.update(state_fields(str(r.get("hash") or ""), k, got.get(k, ""), pinned.get(k, "")))
    return led


def apply(folder, data, variants=None):
    """data (parsed component.toml) and variants ({V: table} from variants.toml, or None) with `verified` laid into each
    [param.<key>], [pinout] and [variant."V".param.<key>] from the stamp files; returns them (modified in place). A
    `verified` already in the TOML (pre-T1) is dropped: only the stamp files count (lib.check fails on a leftover)."""
    from .component import override_rows_of, pinout_hash, row_hash  # lazy: lib.component imports this module

    params = data.get("param") or {}
    cur = {k: row_hash(t) for k, t in params.items() if isinstance(t, dict)}
    over = override_rows_of(params, variants or {})
    cur.update({k: row_hash(merged) for k, (merged, _own) in over.items()})
    if data.get("pin"):
        cur["pinout"] = pinout_hash(data["pin"])
    got = lines(folder, cur)
    for k, t in params.items():
        if isinstance(t, dict):
            t.pop("verified", None)
            if k in got:
                t["verified"] = got[k]
    if isinstance(data.get("pinout"), dict):
        data["pinout"].pop("verified", None)
    if "pinout" in got:
        data.setdefault("pinout", {})["verified"] = got["pinout"]
    for k, (_merged, own) in over.items():
        own.pop("verified", None)
        if k in got:
            own["verified"] = got[k]
    return data, variants


def problems(folder, known=None):
    """[(level, message)] for the review dir of one component: stray files, malformed stamp files and entries, stamps of
    rows that do not exist (WARN; known: the set of stampable keys, None skips it), the pre-T1 in-package review/."""
    folder = Path(folder)
    rdir = review_dir(folder)
    out = []
    legacy = legacy_dir(folder)
    if legacy != rdir and legacy.is_dir() and any(p.is_file() for p in legacy.rglob("*") if not p.name.startswith(".")):
        out.append(("ERROR", f"{legacy.name}/ inside the package: review state lives in review/<Mfr>/<Value>/ "
                             f"(python3 tools/migrate_stamps.py)"))
    if not rdir.is_dir():
        return out
    for p in sorted(rdir.rglob("*")):
        if not p.is_file() or p.name.startswith("."):
            continue
        rel = p.relative_to(rdir)
        if rel.parts[0] == STAMPS and len(rel.parts) == 2 and p.suffix == ".toml":
            continue
        if len(rel.parts) == 1 and p.name in FILES:
            continue
        out.append(("ERROR", f"{_shown(rdir)}/{rel}: only review.toml, export_check.toml, machine.toml and stamps/<login>.toml "
                             f"belong in the review dir (page images live in the git-ignored .review-cache/); delete it"))
    for f in stamp_files(folder, own=True):
        name = f"stamps/{f.name}"
        if not LOGIN_RE.match(f.stem):
            out.append(("ERROR", f"{name}: the file name must be a GitHub login"))
            continue
        try:
            doc = tomllib.loads(f.read_text(encoding="utf-8"))
        except (UnicodeDecodeError, tomllib.TOMLDecodeError) as e:
            out.append(("ERROR", f"{name}: not valid TOML ({e})"))
            continue
        for extra in sorted(set(doc) - {"stamp", "revoke"}):
            out.append(("ERROR", f"{name}: unknown table [{extra}] (only [stamp.<key>] and [revoke.<key>])"))
        for key, e in (doc.get("stamp") or {}).items():
            if not isinstance(e, dict) or set(e) != {"hash", "date"} or not HASH_RE.match(str(e.get("hash"))) \
                    or not DATE_RE.match(str(e.get("date"))):
                out.append(("ERROR", f"{name} [stamp.{key}]: needs exactly hash = \"<12 hex>\" and date = \"YYYY-MM-DD\""))
            elif known is not None and key not in known:
                out.append(("WARN", f"{name} [stamp.{key}]: no such row in this part (a removed row; the stamp counts for "
                                    f"nothing)"))
        for key, e in (doc.get("revoke") or {}).items():
            if not isinstance(e, dict) or set(e) != {"target", "reason"} or not TARGET_RE.match(str(e.get("target"))) \
                    or not str(e.get("reason") or "").strip():
                out.append(("ERROR", f"{name} [revoke.{key}]: needs exactly target = \"<login> <hash12>\" and a reason"))
    mach = rdir / MACHINE
    if mach.is_file():
        doc = _toml(mach)
        if doc is None:
            out.append(("ERROR", f"{MACHINE}: not valid TOML"))
        else:
            for key, e in (doc.get("row") or {}).items():
                v = e.get("verified") if isinstance(e, dict) else None
                if not isinstance(v, str) or v.startswith("human:") or not _machine_ok(v):
                    out.append(("ERROR", f"{MACHINE} [row.{key}]: needs verified = \"<who> <date> <method>\", never a "
                                         f"human: stamp (those live in stamps/<login>.toml)"))
                elif set(e) != {"verified", "hash"} or not HASH_RE.match(str(e.get("hash"))):
                    out.append(("ERROR", f"{MACHINE} [row.{key}]: needs exactly verified and hash = \"<12 hex>\" (the "
                                         f"row's hash when the machine checked it)"))
    return out


MACHINE_RE = re.compile(r"^\S+ (\d{4}-\d{2}-\d{2}) \S.*$")  # "<who> <YYYY-MM-DD> <method>" (docs/spec/extract.md)


def _machine_ok(v):
    import datetime
    m = MACHINE_RE.match(v)
    try:
        return bool(m) and bool(datetime.date.fromisoformat(m[1]))
    except ValueError:
        return False


def _shown(rdir):
    """review/<Mfr>/<Value> (the review dir as a repo-relative path when there is a repo)."""
    return "/".join(Path(rdir).parts[-3:])


def entry_text(key, h12, date, mark=False):
    """TOML text of one stamp entry."""
    return f'[stamp."{key}"]{"  " + MARK if mark else ""}\nhash = "{h12}"\ndate = "{date}"\n'


def write_stamps(path, entries, header=None):
    """Write stamps/<login>.toml with `entries` merged in (merged_text). Returns the text written."""
    text = merged_text(path, entries, header)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return text


def merged_text(path, entries, header=None):
    """Text of stamps/<login>.toml with `entries` {key: (hash12, date, mark)} merged into what is there (an entry for the
    same key is replaced; revokes kept); keys sorted. ValueError when the file there is not valid TOML."""
    path = Path(path)
    if path.is_file():
        try:
            tomllib.loads(path.read_text(encoding="utf-8"))
        except (UnicodeDecodeError, tomllib.TOMLDecodeError) as e:
            raise ValueError(f"{path.name} is not valid TOML ({e})")
    old = _toml(path) or {}
    rows = {k: (e["hash"], e["date"], False) for k, e in (old.get("stamp") or {}).items() if isinstance(e, dict)}
    marks = set()
    if path.is_file():  # keep an approval mark on entries not rewritten now
        for ln in path.read_text(encoding="utf-8").splitlines():
            m = re.match(r'^\[stamp\."([^"]+)"\]\s*#', ln)
            if m:
                marks.add(m[1])
    rows = {k: (h, d, k in marks) for k, (h, d, _m) in rows.items()}
    rows.update(entries)
    text = header or f"# Human stamps by {path.stem} (docs/spec/stamps.md). Written by tools/stamp.py.\n"
    for k in sorted(rows):
        h, d, mark = rows[k]
        text += "\n" + entry_text(k, h, d, mark)
    for k, e in sorted((old.get("revoke") or {}).items()):
        text += f'\n[revoke."{k}"]\ntarget = "{e.get("target", "")}"\nreason = {_q(e.get("reason", ""))}\n'
    tomllib.loads(text)  # fail closed before writing
    return text


def _q(s):
    return '"' + str(s).replace("\\", "\\\\").replace('"', '\\"') + '"'
