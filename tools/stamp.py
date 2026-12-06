#!/usr/bin/env python3
"""Write a person's human stamp for rows they checked against the datasheet. Run by the PERSON who checked; by convention
agents never run it on real data (docs/spec/review.md "Runs").

Usage (repo root):
  python3 tools/stamp.py [--who <github-login>] <Value>:<key> [...] [--from FILE] [--root R]
--who defaults to your GitHub login (`gh api user --jq .login`); library CI requires it to equal the PR author.
<Value> is the component directory name (components/<Mfr>/<Value>/), <key> the [param.<key>] row, or `variant.<V>.<key>`
for a variants.toml override (hash of base row + override fields: docs/spec/review.md); FILE holds one <Value>:<key> per
line (blank lines and # comments ignored). <Value>:pinout stamps the pin table (its hash is the [[pin]] list's;
docs/spec/review-view.md).

Each row gets an entry in your own file, review/<Mfr>/<Value>/stamps/<github-login>.toml (docs/spec/review.md "Stamp
files"): `[stamp."<key>"]` with hash = the row's hash[:12] and date = today (replacing your earlier entry for that row;
other people's files are never touched). It reads back as `human:<github-login> <YYYY-MM-DD> row <row-hash[:12]>`: your
GitHub account, the day, and the row you saw. No PDF, image or evidence hash is checked: the stamp is your judgement of the
row against the datasheet. The package (components/<Mfr>/<Value>/) is not changed, so a stamp asks for no component tag.
All or nothing; refused: unknown component or key, unreadable TOML, a variants override of a row that does not matter
(REFERENCE), or CLAUDECODE set (an agent's shell) without --approved-in-claude-code (the person approved the exact command
at Claude Code's permission prompt; the entry's header then ends with a comment saying so).
Exit 0 = written and regenerated, 1 = refused, 2 = written but the regeneration failed. After writing, this tool runs
`tools/verify.py --regen <the stamped component dirs>` itself: it re-pins the stamp in review.toml and the top-level
summaries, so the stamp PR does not fail CI's staleness checks. --no-regen skips it (then run the line it prints).
"""

import argparse
import datetime
import os
import re
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(1, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from lib import stamps as STAMPS  # noqa: E402  (where a person's stamps live)
from lib.component import GITHUB_LOGIN, override_rows, pinout_hash, row_hash  # noqa: E402  (the stamp's name part and hashes, as lib checks them)

WHO_RE = re.compile(f"^{GITHUB_LOGIN}\\Z")
AGENT = ("refused: running inside Claude Code (CLAUDECODE is set); a person runs stamp.py in their own shell, or approves "
         "the Claude Code permission prompt for the exact command with --approved-in-claude-code")
MARK = STAMPS.MARK
GH_FIX = "run `gh auth login`, or pass --who <github-login>"


def github_login(timeout=20):
    """(login, None) from `gh api user --jq .login`, else (None, why)."""
    try:
        r = subprocess.run(["gh", "api", "user", "--jq", ".login"], capture_output=True, text=True, timeout=timeout)
    except FileNotFoundError:
        return None, f"gh is not installed: {GH_FIX}"
    except subprocess.TimeoutExpired:
        return None, f"gh api user timed out: {GH_FIX}"
    login = r.stdout.strip()
    if r.returncode or not login:
        detail = (r.stderr.strip().splitlines() or ["no login printed"])[-1]
        return None, f"gh api user failed ({detail}): {GH_FIX}"
    return login, None


def component_dir(root, value):
    found = sorted(p.parent for p in (Path(root) / "components").glob(f"*/{value}/component.toml"))
    return found[0] if len(found) == 1 else None


def check_row(root, value, key):
    """(component dir, stamp suffix "row <row12>", None) for a row that may be stamped, else (None, None, reason). The
    suffix binds the row as it is now, so a later edit of the number lapses the stamp. key "pinout": the pin list (suffix
    "pins <pins12>"; docs/spec/review-view.md "Pinout stamp"). Nothing about the PDF or local evidence is checked."""
    d = component_dir(root, value)
    if d is None:
        return None, None, f"no component directory components/*/{value}/ (use the directory name, not a variant)"
    pin = key == "pinout"
    try:
        data = tomllib.loads((d / "component.toml").read_bytes().decode())
    except (UnicodeDecodeError, tomllib.TOMLDecodeError) as e:
        return None, None, f"{d.name}/component.toml is not valid TOML ({e})"
    if key.startswith("variant."):
        try:
            table = (override_rows(d, data.get("param", {})).get(key) or (None,))[0]  # base row + override fields
        except tomllib.TOMLDecodeError as e:
            return None, None, f"{d.name}/variants.toml is not valid TOML ({e})"
    else:
        table = data.get("pin") if pin else data.get("param", {}).get(key)
    if not table:
        if key.startswith("variant."):
            return None, None, f"no override {key} in {d.name}/variants.toml"
        return None, None, f"no [[pin]] in {d.name}/component.toml" if pin else f"no [param.{key}] in {d.name}/component.toml"
    try:
        with open(STAMPS.review_dir(d) / STAMPS.LEDGER, "rb") as f:
            ledger = tomllib.load(f)
    except (OSError, tomllib.TOMLDecodeError):
        ledger = {}  # no ledger yet: verify --regen creates it after the stamp
    row = ledger.get("pinout") if pin else ledger.get("row", {}).get(key)
    if isinstance(row, dict) and row.get("state") == "REFERENCE":
        return None, None, "reference row, nothing to stamp"
    h = pinout_hash(table) if pin else row_hash(table)
    return d, f"{'pins' if pin else 'row'} {h[:12]}", None


def read_refs(args_refs, from_file):
    refs = list(args_refs)
    if from_file:
        for ln in Path(from_file).read_text().splitlines():
            ln = ln.split("#", 1)[0].strip()
            if ln:
                refs.append(ln)
    return refs


def stamp(root, who, refs, today=None, approved=False):
    """(exit code, printed lines). Writes only when every ref passes check_row; files replaced atomically. Under
    CLAUDECODE only with approved=True (the permission prompt showed the person this exact command); each entry written
    then carries MARK as a comment on its header."""
    via = bool(os.environ.get("CLAUDECODE"))
    if via and not approved:
        return 1, [AGENT]
    if not WHO_RE.match(who or ""):
        return 1, [f"refused: --who '{who}' is not a GitHub login (1-39 letters, digits or single inner hyphens)"]
    if not refs:
        return 1, ["refused: no <Value>:<key> given"]
    date = (today or datetime.date.today()).isoformat()
    plan, bad = {}, []
    for ref in dict.fromkeys(refs):
        value, sep, key = ref.partition(":")
        if not sep or not value or not key:
            bad.append(f"refused {ref}: expected <Value>:<key>")
            continue
        d, suffix, why = check_row(root, value, key)
        if why:
            bad.append(f"refused {ref}: {why}")
        else:
            plan.setdefault(d, []).append((key, suffix.split()[1]))
    if bad:
        return 1, bad + ["nothing written"]
    out, new = [], {}
    for d, rows in plan.items():
        file = STAMPS.review_dir(d) / STAMPS.STAMPS / f"{who}.toml"
        mine = {k: e for k, e in (_mine(file).get("stamp") or {}).items() if isinstance(e, dict)}
        try:
            new[file] = STAMPS.merged_text(file, {key: (h12, date, via) for key, h12 in rows})
        except ValueError as e:
            return 1, [f"refused {d.name}: {e}", "nothing written"]
        for key, h12 in rows:
            was = mine.get(key)
            old = STAMPS.line(who, was["date"], was["hash"], key) if was else "(no stamp of yours)"
            out.append(f"{d.name}:{key}: {old} -> {STAMPS.line(who, date, h12, key)}")
    temps = {}
    try:
        for file, text in new.items():
            file.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp = tempfile.mkstemp(dir=file.parent, prefix=f".{file.name}.")
            with os.fdopen(fd, "wb") as f:
                f.write(text.encode())
            temps[file] = tmp
            os.chmod(tmp, (file.stat().st_mode & 0o7777) if file.exists() else 0o644)
        for file, tmp in temps.items():
            os.replace(tmp, file)
    finally:
        for tmp in temps.values():
            if os.path.exists(tmp):
                os.unlink(tmp)
    out.append("next: python3 tools/verify.py --regen " + " ".join(str(d.relative_to(root)) for d in plan))
    return 0, out


def _mine(file):
    try:
        return tomllib.loads(Path(file).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError):
        return {}


def regen(root, dirs, runner=subprocess.run):
    """(exit code, one printed line): `tools/verify.py --regen <dirs>` run from root; its PASS or FAIL line, cut to 300 characters."""
    p = runner([sys.executable, "tools/verify.py", "--regen", *dirs], cwd=root, capture_output=True, text=True)
    lines = [ln for ln in (p.stdout or "").splitlines() if ln.strip()]
    first = next((ln for ln in lines if ln.startswith(("PASS", "FAIL"))), lines[0] if lines else "(no output)")
    return p.returncode, "regen: " + (first if len(first) <= 300 else first[:297] + "...")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="tools/stamp.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("refs", nargs="*", metavar="Value:key", help="row to stamp: component directory name and param key")
    ap.add_argument("--who", metavar="GITHUB_LOGIN", help="your GitHub login (default: gh api user --jq .login)")
    ap.add_argument("--from", dest="from_file", metavar="FILE", help="file with one Value:key per line (# comments ok)")
    ap.add_argument("--root", default=Path(__file__).resolve().parent.parent, help="library repo root (default: this repo)")
    ap.add_argument("--no-regen", action="store_true", help="do not run tools/verify.py --regen on the stamped components")
    ap.add_argument("--approved-in-claude-code", action="store_true",
                    help="inside Claude Code only: set by the command the person approved at the permission prompt")
    a = ap.parse_args(argv)
    who = a.who
    if os.environ.get("CLAUDECODE") and not a.approved_in_claude_code:
        print(AGENT)
        return 1
    if who is None:
        who, why = github_login()
        if why:
            print(f"refused: no --who and {why}")
            return 1
    root = Path(a.root).resolve()
    rc, lines = stamp(root, who, read_refs(a.refs, a.from_file), approved=a.approved_in_claude_code)
    if rc == 0 and not a.no_regen and (root / "tools" / "verify.py").is_file() and lines and lines[-1].startswith("next: "):
        dirs = lines.pop().split()[4:]  # "next: python3 tools/verify.py --regen <dirs>"
        rrc, line = regen(root, dirs)
        lines.append(line if rrc == 0 else line + "; stamps are written, rerun: python3 tools/verify.py --regen " + " ".join(dirs))
        rc = 0 if rrc == 0 else 2
    print("\n".join(lines))
    return rc


if __name__ == "__main__":
    sys.exit(main())
