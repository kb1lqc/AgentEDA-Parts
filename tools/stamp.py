#!/usr/bin/env python3
"""Write a person's human stamp into rows they checked against the datasheet. Run by the PERSON who checked; by convention
agents never run it on real data (docs/spec/review.md "Runs").

Usage (repo root):
  python3 tools/stamp.py [--who <github-login>] <Value>:<key> [...] [--from FILE] [--root R]
--who defaults to your GitHub login (`gh api user --jq .login`); library CI requires it to equal the PR author.
<Value> is the component directory name (components/<Mfr>/<Value>/), <key> the [param.<key>] row, or `variant.<V>.<key>`
for a variants.toml override (stamped under its quoted [variant."<V>".param.<key>] header, hash of base row + override
fields: docs/spec/review.md); FILE holds one
<Value>:<key> per line (blank lines and # comments ignored). <Value>:pinout stamps the pin table: [pinout] verified =
"human:<github-login> <YYYY-MM-DD> pins <pins-hash[:12]>" (docs/spec/review-view.md).

Each row gets `verified = "human:<github-login> <YYYY-MM-DD> row <row-hash[:12]>"` (replacing any stamp): your GitHub
account, the day, and the row you saw. No PDF, image or evidence hash is checked: the stamp is your judgement of the row
against the datasheet. All or nothing; refused: unknown component or key, unreadable TOML, a variants override of a row
that does not matter (REFERENCE), or CLAUDECODE set (an agent's shell) without --approved-in-claude-code (the person approved
the exact command at Claude Code's permission prompt; the stamp line then ends with a comment saying so). Line endings and a comment on a replaced
verified line are kept.
Exit 0 = written and regenerated, 1 = refused, 2 = written but the regeneration failed. After writing, this tool runs
`tools/verify.py --regen <the stamped component dirs>` itself: it re-pins the stamp in review.toml and rewrites the README,
so the stamp PR does not fail CI's lib.readme staleness check. --no-regen skips it (then run the line it prints).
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
from lib.component import GITHUB_LOGIN, override_rows, pinout_hash, row_hash  # noqa: E402  (the stamp's name part and hashes, as lib checks them)

WHO_RE = re.compile(f"^{GITHUB_LOGIN}\\Z")
AGENT = ("refused: running inside Claude Code (CLAUDECODE is set); a person runs stamp.py in their own shell, or approves "
         "the Claude Code permission prompt for the exact command with --approved-in-claude-code")
MARK = "# stamped via Claude Code, approved by the person at its permission prompt"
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
VERIFIED_LINE = re.compile(r'^(\s*verified\s*=\s*)("[^"\\]*"|\'[^\']*\')(.*)$', re.S)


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
        with open(d / "review" / "review.toml", "rb") as f:
            ledger = tomllib.load(f)
    except (OSError, tomllib.TOMLDecodeError):
        ledger = {}  # no ledger yet: verify --regen creates it after the stamp
    row = ledger.get("pinout") if pin else ledger.get("row", {}).get(key)
    if isinstance(row, dict) and row.get("state") == "REFERENCE":
        return None, None, "reference row, nothing to stamp"
    h = pinout_hash(table) if pin else row_hash(table)
    return d, f"{'pins' if pin else 'row'} {h[:12]}", None


def override_ref(key):
    """("<V>", "<key>") of a `variant.<V>.<key>` row key (a variant name may hold dots, a key does not)."""
    name, _, k = key[len("variant."):].rpartition(".")
    return name, k


def set_stamp(text, key, stamp):
    """component.toml text (variants.toml for a `variant.<V>.<key>` row) with `verified = "<stamp>"` in [param.<key>] or
    [variant."<V>".param.<key>] (replaced keeping any trailing comment and the line ending, else inserted after `cite`).
    ValueError when the edit is not exactly that."""
    lines = text.split("\n")  # a "\r" stays at the end of its line
    if key.startswith("variant."):
        name, k = override_ref(key)
        heads = (f'[variant."{name}".param.{k}]', f"[variant.{name}.param.{k}]")
        label = heads[0]
    else:
        heads, label = (f"[param.{key}]",), f"[param.{key}]"
    start = next((i for i, ln in enumerate(lines) if ln.strip() in heads), None)
    if start is None:
        raise ValueError(f"{label} header not found")
    end = next((i for i in range(start + 1, len(lines)) if lines[i].lstrip().startswith("[")), len(lines))
    span = range(start + 1, end)
    old = next((i for i in span if re.match(r"\s*verified\s*=", lines[i])), None)
    if old is not None:
        m = VERIFIED_LINE.match(lines[old])
        if not m:
            raise ValueError(f"{label}: verified line is not a one-line string")
        lines[old] = f'{m.group(1)}"{stamp}"{m.group(3)}'
    else:
        cite = next((i for i in span if re.match(r"\s*cite\s*=", lines[i])), None)
        if cite is None:
            raise ValueError(f"{label} has no cite line")
        eq = lines[cite].index("=")
        cr = "\r" if lines[cite].endswith("\r") else ""
        lines.insert(cite + 1, ("verified".ljust(eq) if eq > len("verified") else "verified ") + f'= "{stamp}"{cr}')
    out = "\n".join(lines)
    try:
        before, after = tomllib.loads(text), tomllib.loads(out)
    except tomllib.TOMLDecodeError as e:
        raise ValueError(f"not valid TOML ({e})")
    if key.startswith("variant."):
        before["variant"][name]["param"][k]["verified"] = stamp
    else:
        before["param"][key]["verified"] = stamp
    if before != after:
        raise ValueError(f"{label}: edit would change more than the stamp")
    return out


def set_pinout_stamp(text, stamp):
    """component.toml text with `verified = "<stamp>"` in [pinout] (the line replaced keeping a trailing comment and the
    line ending, else inserted under the header; the table appended when absent). ValueError when the edit is not that."""
    lines = text.split("\n")
    start = next((i for i, ln in enumerate(lines) if ln.strip() == "[pinout]"), None)
    if start is None:
        out = text.rstrip("\n") + f'\n\n[pinout]\nverified = "{stamp}"\n'
    else:
        end = next((i for i in range(start + 1, len(lines)) if lines[i].lstrip().startswith("[")), len(lines))
        old = next((i for i in range(start + 1, end) if re.match(r"\s*verified\s*=", lines[i])), None)
        if old is None:
            cr = "\r" if lines[start].endswith("\r") else ""
            lines.insert(start + 1, f'verified = "{stamp}"{cr}')
        else:
            m = VERIFIED_LINE.match(lines[old])
            if not m:
                raise ValueError("[pinout]: verified line is not a one-line string")
            lines[old] = f'{m.group(1)}"{stamp}"{m.group(3)}'
        out = "\n".join(lines)
    try:
        before, after = tomllib.loads(text), tomllib.loads(out)
    except tomllib.TOMLDecodeError as e:
        raise ValueError(f"not valid TOML ({e})")
    before["pinout"] = {**before.get("pinout", {}), "verified": stamp}
    if before != after:
        raise ValueError("[pinout]: edit would change more than the stamp")
    return out


def read_refs(args_refs, from_file):
    refs = list(args_refs)
    if from_file:
        for ln in Path(from_file).read_text().splitlines():
            ln = ln.split("#", 1)[0].strip()
            if ln:
                refs.append(ln)
    return refs


def mark_line(text, stamp):
    """text with MARK appended to the line carrying `"<stamp>"` when that line has no comment (the stamp string itself,
    and so every parser of it, is unchanged)."""
    lines = text.split("\n")
    for i, ln in enumerate(lines):
        m = VERIFIED_LINE.match(ln)
        if m and m.group(2)[1:-1] == stamp and "#" not in m.group(3):
            cr = "\r" if ln.endswith("\r") else ""
            lines[i] = ln.rstrip("\r") + "  " + MARK + cr
            break
    return "\n".join(lines)


def stamp(root, who, refs, today=None, approved=False):
    """(exit code, printed lines). Writes only when every ref passes check_row; files replaced atomically. Under
    CLAUDECODE only with approved=True (the permission prompt showed the person this exact command); the stamp line then
    carries MARK as a trailing comment."""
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
            plan.setdefault(d, []).append((key, f"human:{who} {date} {suffix}"))
    if bad:
        return 1, bad + ["nothing written"]
    out, new = [], {}
    for d, rows in plan.items():
        text = (d / "component.toml").read_bytes().decode()
        old = tomllib.loads(text)
        vfile = d / "variants.toml"
        vtext = vfile.read_bytes().decode() if vfile.is_file() else ""
        vold, vorig = (tomllib.loads(vtext) if vtext else {}), vtext
        for key, s in rows:
            try:
                if key.startswith("variant."):
                    vtext = set_stamp(vtext, key, s)
                    vtext = mark_line(vtext, s) if via else vtext
                else:
                    text = set_pinout_stamp(text, s) if key == "pinout" else set_stamp(text, key, s)
                    text = mark_line(text, s) if via else text
            except ValueError as e:
                return 1, [f"refused {d.name}:{key}: {e}", "nothing written"]
            if key.startswith("variant."):
                nm, k = override_ref(key)
                was = vold["variant"][nm]["param"][k]
            else:
                was = (old.get("pinout") if key == "pinout" else old["param"][key]) or {}
            out.append(f"{d.name}:{key}: {was.get('verified') or '(no stamp)'} -> {s}")
        new[d / "component.toml"] = text
        if vtext != vorig:
            new[vfile] = vtext
    temps = {}
    try:
        for file, text in new.items():
            fd, tmp = tempfile.mkstemp(dir=file.parent, prefix=f".{file.name}.")
            with os.fdopen(fd, "wb") as f:
                f.write(text.encode())
            temps[file] = tmp
            os.chmod(tmp, file.stat().st_mode & 0o7777)
        for file, tmp in temps.items():
            os.replace(tmp, file)
    finally:
        for tmp in temps.values():
            if os.path.exists(tmp):
                os.unlink(tmp)
    out.append("next: python3 tools/verify.py --regen " + " ".join(str(d.relative_to(root)) for d in plan))
    return 0, out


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
