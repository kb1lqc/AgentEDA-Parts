#!/usr/bin/env python3
"""Decide whether CI may merge a pull request by itself (docs/spec/stamps.md "Auto-merge"; AgentEDA docs/workspace.md
rules 5, 9 and 10). Never merges: .github/workflows/automerge.yml acts on the verdict.

Usage (repo root; CI runs main's copy of this file, never the PR's):
  python3 tools/automerge.py --main REF --head REF --author LOGIN [--approvals L1,L2] [--root R] [--comment]
REF are git revisions in this repo: --main the current main, --head the PR head. The PR's changes are
`git diff --name-status --no-renames MERGE_BASE HEAD`. Classes:
  stamp-only  every changed file is review/<Mfr>/<Value>/stamps/<author>.toml (login compared case-insensitively),
              changed or added, never deleted, and every change is append-only and hash-matched (stamp_problems).
              Merge: yes. A new revoke merges too (anyone may revoke, rule 3); the stamp it revokes stops counting.
  part        every changed file is under components/<Mfr>/<Value>/ (a component.toml never deleted), one of
              review/<Mfr>/<Value>/{review.toml,export_check.toml,machine.toml}, docs/PARTS.md, docs/EQUATIONS.md,
              or README.md with changes only inside the generated review-status block. Merge: yes, unless it lapses a
              current human stamp: then only with an approval from someone other than the author (--approvals).
  manual      anything else (tools, lib, tests, docs, workflows, stamp files mixed with any other file).
              Merge: no; a person merges.
A stamp lapses when a row or the pinout is HUMAN_VERIFIED on main (main's ledger hashes with main's stamp files,
lib.stamps.ledger) and the PR head's ledger gives it another hash or drops it. Prints JSON {class, merge, reasons, lapsed, needs_approval};
with --comment, the lapsed-stamp PR comment markdown instead ('' when nothing lapses). Exit 0 = a verdict, 1 = a tool
error (git failed).
"""

import argparse
import fnmatch
import json
import os
import re
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from lib import stamps as S  # noqa: E402

STAMP_FILE = re.compile(rf"^review/([^/]+)/([^/]+)/stamps/({S.LOGIN})\.toml$")
COMPONENT = re.compile(r"^components/([^/]+)/([^/]+)/.+$")
REVIEW_FILE = re.compile(rf"^review/([^/]+)/([^/]+)/({'|'.join(map(re.escape, S.FILES))})$")
GENERATED = ("docs/PARTS.md", "docs/EQUATIONS.md")
START, END = "<!-- review-status:start -->", "<!-- review-status:end -->"  # lib.readme
MARKER = "<!-- lapsed-stamps -->"


class ToolError(Exception):
    pass


def git(root, *args):
    r = subprocess.run(["git", "-C", str(root), *args], capture_output=True)
    if r.returncode:
        raise ToolError(f"git {' '.join(args)} failed: {r.stderr.decode(errors='replace').strip()}")
    return r.stdout.decode("utf-8")


def show(root, rev, path):
    """File text at rev, or None when the path does not exist there."""
    r = subprocess.run(["git", "-C", str(root), "cat-file", "-e", f"{rev}:{path}"], capture_output=True)
    return None if r.returncode else git(root, "show", f"{rev}:{path}")


def toml_at(root, rev, path):
    """Parsed TOML at rev ({} when absent); None when present but not valid TOML."""
    text = show(root, rev, path)
    if text is None:
        return {}
    try:
        return tomllib.loads(text)
    except tomllib.TOMLDecodeError:
        return None


def changes(root, mb, head):
    """[(status letter, path)] between the merge base and head, renames as delete plus add."""
    out = git(root, "diff", "--name-status", "--no-renames", "--no-textconv", "--no-ext-diff", "-z", mb, head)
    f = [x for x in out.split("\0") if x]
    return [(f[i][0], f[i + 1]) for i in range(0, len(f), 2)]


def ledger_hashes(doc, human_only=False):
    """{key: full hash} of a parsed review.toml: `pinout` and each [row.<key>]; human_only keeps HUMAN_VERIFIED ones
    (doc then has its states laid in: verified_at)."""
    out = {}
    rows = [("pinout", doc.get("pinout"))] + list(_entries(doc, "row").items())
    for k, r in rows:
        if isinstance(r, dict) and isinstance(r.get("hash"), str) and (not human_only or r.get("state") == "HUMAN_VERIFIED"):
            out[k] = r["hash"]
    return out


def verified_at(root, rev, mfr, value):
    """The part's ledger at rev with each row's state laid in from the stamp files at rev (lib.stamps.ledger: the
    committed ledger holds no stamp), {} when rev has no ledger."""
    base = f"review/{mfr}/{value}"
    led = toml_at(root, rev, f"{base}/{S.LEDGER}")
    if not led:
        return {}
    with tempfile.TemporaryDirectory(prefix="automerge-") as t:
        comp = Path(t) / "components" / mfr / value
        comp.mkdir(parents=True)
        names = git(root, "ls-tree", "-r", "--name-only", rev, "--", f"{base}/").splitlines()
        for name in names:
            if name.endswith(".toml") and (name == f"{base}/{S.MACHINE}" or name.startswith(f"{base}/{S.STAMPS}/")):
                f = Path(t) / name
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_text(show(root, rev, name) or "", encoding="utf-8")
        return S.ledger(comp, led)


def _entries(doc, table):
    t = doc.get(table)
    return dict(t) if isinstance(t, dict) else {}


def stamp_problems(root, main, mb, head, path, mfr, value):
    """Why one changed stamps/<login>.toml is not append-only and hash-matched (empty = it is). Allowed: a new
    [stamp.<key>]; a changed one only when its old hash no longer matches main's row (refreshing one's own stale stamp);
    a new [revoke.<key>] naming a stamp that is on main. Every new or changed stamp hash = main's row hash[:12]."""
    who = f"{path}"
    head_doc, old_doc = toml_at(root, head, path), toml_at(root, mb, path)
    if head_doc is None or old_doc is None:
        return [f"{who}: not valid TOML"]
    out = [f"{who}: unknown table [{t}]" for t in sorted(set(head_doc) - {"stamp", "revoke"})]
    out += [f"{who}: [{t}] is not a table" for t in ("stamp", "revoke") if t in head_doc and not isinstance(head_doc[t], dict)]
    if show(root, main, f"components/{mfr}/{value}/component.toml") is None:
        return out + [f"{who}: no component {mfr}/{value} on main"]
    ledger = toml_at(root, main, f"review/{mfr}/{value}/{S.LEDGER}")
    rows = ledger_hashes(ledger or {})
    new, old = _entries(head_doc, "stamp"), _entries(old_doc, "stamp")
    for k in sorted(set(old) - set(new)):
        out.append(f"{who} [stamp.{k}]: removed (append-only)")
    for k in sorted(new):
        e = new[k]
        if not isinstance(e, dict) or set(e) != {"hash", "date"} or not S.HASH_RE.match(str(e.get("hash"))) \
                or not S.DATE_RE.match(str(e.get("date"))):
            out.append(f"{who} [stamp.{k}]: malformed")
            continue
        if old.get(k) == e:
            continue
        cur = rows.get(k, "")[:12]
        if not cur:
            out.append(f"{who} [stamp.{k}]: no such row in main's ledger")
        elif e["hash"] != cur:
            out.append(f"{who} [stamp.{k}]: hash {e['hash']} is not main's row hash {cur}")
        elif k in old and isinstance(old[k], dict) and old[k].get("hash") == cur:
            out.append(f"{who} [stamp.{k}]: changes a current stamp (append-only)")
    newr, oldr = _entries(head_doc, "revoke"), _entries(old_doc, "revoke")
    for k in sorted(set(oldr) | set(newr)):
        if k in oldr and newr.get(k) != oldr[k]:
            out.append(f"{who} [revoke.{k}]: changed or removed (append-only)")
            continue
        if k in oldr:
            continue
        e = newr[k]
        m = S.TARGET_RE.match(str(e.get("target"))) if isinstance(e, dict) and set(e) == {"target", "reason"} \
            and str(e.get("reason") or "").strip() else None
        if not m:
            out.append(f"{who} [revoke.{k}]: needs exactly target = \"<login> <hash12>\" and a reason")
        elif not _stamp_on_main(root, main, mfr, value, m[1], k, m[2]):
            out.append(f"{who} [revoke.{k}]: {m[1]} has no stamp {m[2]} for this row on main")
    return out


def _stamp_on_main(root, main, mfr, value, login, key, h12):
    files = git(root, "ls-tree", "--name-only", f"{main}:review/{mfr}/{value}/stamps") \
        if show(root, main, f"review/{mfr}/{value}/stamps") is not None else ""
    for name in files.splitlines():
        if name.removesuffix(".toml").casefold() == login.casefold():
            e = _entries(toml_at(root, main, f"review/{mfr}/{value}/stamps/{name}") or {}, "stamp").get(key)
            return isinstance(e, dict) and e.get("hash") == h12
    return False


def _outside_block(text):
    if text is None:
        return None
    a, b = text.find(START), text.find(END)
    return text if a < 0 or b < a else text[:a] + text[b:]


def lapsed(root, main, head, parts):
    """{"Mfr/Value": [keys]} whose HUMAN_VERIFIED hash on main differs from (or is missing in) head's ledger."""
    out = {}
    for mfr, value in sorted(parts):
        p = f"review/{mfr}/{value}/{S.LEDGER}"
        was = ledger_hashes(verified_at(root, main, mfr, value), human_only=True)
        now = ledger_hashes(toml_at(root, head, p) or {})
        keys = sorted(k for k, h in was.items() if now.get(k) != h)
        if keys:
            out[f"{mfr}/{value}"] = keys
    return out


def classify(root, main, head, author, approvals=()):
    mb = git(root, "merge-base", main, head).strip()
    ch = changes(root, mb, head)
    v = {"class": "manual", "merge": False, "reasons": [], "lapsed": {}, "needs_approval": False}
    if not ch:
        v["reasons"].append("no changes")
        return v
    stamp, part, other, generated = [], set(), [], False
    for st, path in ch:
        m = STAMP_FILE.match(path)
        if m:
            stamp.append((st, path, m))
            continue
        c = COMPONENT.match(path) or REVIEW_FILE.match(path)
        if c:
            if st == "D" and path.endswith("/component.toml"):
                other.append(f"{path}: deletes a component")
            part.add((c[1], c[2]))
        elif path in GENERATED or path == "README.md" and _outside_block(show(root, mb, path)) == \
                _outside_block(show(root, head, path)):
            generated = True
        else:
            other.append(f"{path}: outside the auto-merge paths")
    if other:
        v["reasons"] += other
        return v
    if stamp and (part or generated):
        v["reasons"].append("stamp files mixed with other changes (a stamp-only PR changes stamp files only)")
        return v
    if not stamp and not part:
        v["reasons"].append("only generated files changed")
        return v
    if stamp:
        v["class"] = "stamp-only"
        for st, path, m in stamp:
            if m[3].casefold() != author.casefold():
                v["reasons"].append(f"{path}: not the author's ({author}) own file")
            elif st == "D":
                v["reasons"].append(f"{path}: deleted")
            else:
                v["reasons"] += stamp_problems(root, main, mb, head, path, m[1], m[2])
        v["merge"] = not v["reasons"]
        return v
    v["class"] = "part"
    v["lapsed"] = lapsed(root, main, head, part)
    if v["lapsed"]:
        v["needs_approval"] = True
        ok = [a for a in approvals if a and a.casefold() != author.casefold()]
        if not ok:
            v["reasons"].append("lapses a current human stamp: needs one approval from an engineer other than the author")
    v["merge"] = not v["reasons"]
    return v


def owners(root, rev, path):
    """CODEOWNERS owners of path at rev (.github/CODEOWNERS, then CODEOWNERS, then docs/CODEOWNERS; last match wins).
    Patterns: `*`, a directory `dir/` (matches below it), or a glob matched against the whole path; a leading `/` is
    ignored (patterns are rooted)."""
    for f in (".github/CODEOWNERS", "CODEOWNERS", "docs/CODEOWNERS"):
        text = show(root, rev, f)
        if text is not None:
            break
    else:
        return []
    found = []
    for ln in text.splitlines():
        ln = ln.split("#", 1)[0].split()
        if len(ln) < 2:
            continue
        pat = ln[0].lstrip("/")
        hit = pat == "*" or (pat.endswith("/") and path.startswith(pat)) or fnmatch.fnmatchcase(path, pat) \
            or fnmatch.fnmatchcase(path, pat.rstrip("/") + "/*")
        if hit:
            found = ln[1:]
    return found


def comment(root, main, v):
    """The lapsed-stamp PR comment ('' when nothing lapses)."""
    if not v["lapsed"]:
        return ""
    lines = [MARKER, "**Lapsed stamps.** This PR changes rows that carry a current human stamp; after merge they are no "
                     "longer checked and the part's label drops (rule 10). It merges by itself after one approval from "
                     "an engineer other than the author.", ""]
    for part, keys in v["lapsed"].items():
        mfr, value = part.split("/")
        who = owners(root, main, f"components/{mfr}/{value}/component.toml")
        lines.append(f"- {value}: {', '.join(f'`{k}`' for k in keys)}" + (f" (owners: {' '.join(who)})" if who else ""))
    values = " ".join(p.split("/")[1] for p in v["lapsed"])
    lines += ["", f"Re-check after merge: `agenteda review show {values}` (or `python3 tools/review.py {values}`)."]
    return "\n".join(lines) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(prog="tools/automerge.py", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--main", required=True, metavar="REF", help="current main")
    ap.add_argument("--head", required=True, metavar="REF", help="PR head")
    ap.add_argument("--author", required=True, metavar="LOGIN", help="PR author's GitHub login")
    ap.add_argument("--approvals", default="", metavar="L1,L2", help="logins whose latest review approves the PR")
    ap.add_argument("--root", default=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    ap.add_argument("--comment", action="store_true", help="print the lapsed-stamp comment instead of the JSON")
    a = ap.parse_args(argv)
    try:
        v = classify(a.root, a.main, a.head, a.author, a.approvals.split(","))
        print(comment(a.root, a.main, v), end="") if a.comment else print(json.dumps(v, indent=1))
    except (ToolError, UnicodeDecodeError) as e:
        print(f"automerge: FAIL: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
