#!/usr/bin/env python3
"""Equation records of the library (docs/spec/equations.md). Thin wrapper over lib/equations.py.

Usage (repo root; `--root R` before the command, default this repo):
  python3 tools/equations.py check [<Value> ...] [--log FILE]   record errors, lint and the CI Python pin guard
  python3 tools/equations.py new <Value>:<fn>           append a record skeleton (every TODO is FIX_FIRST) to equations.toml
  python3 tools/equations.py lint [targets] [--log FILE] [--notes]   lint ERRORS `id: rule: detail` (block stamp); the advisory
                                                      tex NOTES are counted, listed with --notes and in the log
  python3 tools/equations.py dossier [targets] [--out FILE]   Markdown input for a verifier (record, source, lint, EXAMPLES)
  python3 tools/equations.py probe <id> name=value ...  evaluate a registered equation (id: <Value>.<fn> or <Value>:<fn>); numbers are
                                                      floats, true/false/none their values, anything else a string
  python3 tools/equations.py find <terms...>            closest records (at most 8), run before writing an equation
  python3 tools/equations.py index [--out FILE]         id, title, kind, result unit, symbols, state (Markdown)
  python3 tools/equations.py page <Value> ... --out-dir DIR   review page DIR/equations.html + .md (writes only those)
  python3 tools/equations.py stamp [--who LOGIN] [--approved-in-claude-code] <Value>:<fn> [...]   a PERSON writes
                                                      `verified` (never an agent on its own)
Exit 0 = ok / written, 1 = findings or refused, 2 = bad usage. Output: one summary line or the first 5 failures.
stamp refuses when CLAUDECODE is set (an agent's shell) without --approved-in-claude-code (the person approved this exact
command at Claude Code's permission prompt; the stamp line then carries MARK as a trailing comment, as tools/stamp.py
does for rows), when the Python minor version is not the pinned one (lib.equations.PINNED_PYTHON;
check and page then print one WARN line and show UNKNOWN), when a state is not NEW, STALE or MACHINE_ONLY (FIX_FIRST shows
its findings), when lint reports a finding, when the login is not one word, and writes nothing unless every named equation
passes (all or nothing).
"""

import argparse
import datetime
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from lib import equations as eqlib  # noqa: E402

SHOWN = 5


def find_dirs(root, values):
    """Component directories holding equations.toml: all, or those named by Value (directory name)."""
    dirs = eqlib.library_files(root)
    if not values:
        return dirs
    names = {d.name: d for d in dirs}
    missing = [v for v in values if v not in names]
    if missing:
        raise SystemExit("no equations.toml for: " + ", ".join(missing))
    return [names[v] for v in values]


def load_all(root, values=(), import_module=False):
    out = []
    for d in find_dirs(root, list(values)):
        out += eqlib.load_folder(d, import_module)
    return out


def warn_version():
    w = eqlib.version_warning()
    if w:
        print(w)


def select(root, targets, import_module=False):
    """Equations named by targets (`<Value>` or `<Value>:<fn>` or `<Value>.<fn>`); all of the library when empty."""
    if not targets:
        return load_all(root, import_module=import_module)
    out = {}
    for t in targets:
        value, fn = (t.partition(":")[::2] if ":" in t else (t.rsplit(".", 1) + [""])[:2] if "." in t else (t, ""))
        for e in load_all(root, [value], import_module):
            if not fn or e.fn == fn:
                out[e.id] = e
        if fn and not any(e.fn == fn for e in out.values() if e.id.rsplit(".", 1)[0] == value):
            raise SystemExit(f"no equation {value}:{fn}")
    return [out[k] for k in sorted(out)]


def report(label, lines, ok_line, log):
    """Print `PASS <ok_line>` or `FAIL <label>` with the first SHOWN findings; write all of them to `log` when given."""
    if log:
        Path(log).write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
    if lines:
        print(f"FAIL {label}")
        for f in lines[:SHOWN]:
            print("  " + f)
        if len(lines) > SHOWN:
            print(f"  ... {len(lines) - SHOWN} more" + (f" (all in {log})" if log else ""))
        return 1
    print("PASS " + ok_line)
    return 0


def cmd_check(args):
    warn_version()
    eqs = load_all(args.root, args.values)
    fails = eqlib.check_findings(eqs, {e.id: e for e in load_all(args.root)})
    fails += eqlib.pin_matches_ci(args.root)
    notes = eqlib.check_notes(eqs)
    label = f"{eqlib.count_line(eqs)}, {len(notes)} note(s)"
    rc = report(label, fails, label, args.log)
    if args.log and notes:
        with open(args.log, "a", encoding="utf-8") as f:
            f.write("".join(f"NOTE {n}\n" for n in notes))
    return rc


def cmd_lint(args):
    eqs = select(args.root, args.targets)
    by_id = {e.id: e for e in load_all(args.root)}
    lines = [x for e in eqs for x in eqlib.lint_equation(e, by_id)]
    notes = eqlib.check_notes(eqs)
    rc = report(f"lint: {len(lines)} finding(s) in {len(eqs)} equation(s), {len(notes)} note(s)", lines,
                f"lint: {len(eqs)} equation(s), 0 findings, {len(notes)} note(s)", args.log)
    if notes and (args.log or args.notes):
        if args.log:
            with open(args.log, "a", encoding="utf-8") as f:
                f.write("".join(f"NOTE {n}\n" for n in notes))
        if args.notes:
            print("\n".join("NOTE " + n for n in notes))
    return rc


def cmd_new(args):
    value, _, fn = args.ref.partition(":")
    dirs = sorted(Path(args.root).glob(f"components/*/{value}/calc.py")) if value and fn else []
    if not dirs:
        print(f"FAIL new: give <Value>:<fn> for a part with a calc.py (got {args.ref!r})")
        return 2
    path = eqlib.scaffold_into(dirs[0].parent, fn, load_all(args.root))
    n = len(eqlib.todo_fields(eqlib.read_records(path)[fn]))
    print(f"wrote {path.relative_to(args.root)}: {value}.{fn} skeleton, {n} TODO field(s) to fill")
    return 0


def cmd_dossier(args):
    eqs = select(args.root, args.targets, import_module=True)
    text = eqlib.dossier(eqs, {e.id: e for e in load_all(args.root)})
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
        print(f"wrote {args.out} ({len(eqs)} equation(s), {len(text.encode('utf-8'))} bytes)")
    else:
        print(text, end="")
    return 0


def cmd_probe(args):
    kwargs = {}
    for a in args.args:
        name, eq_sign, val = a.partition("=")
        if not (name.isidentifier() and eq_sign):
            print(f"FAIL probe: argument {a!r} is not name=value")
            return 2
        kwargs[name] = eqlib.parse_value(val)
    eqs = select(args.root, [args.id], import_module=True)
    eq = eqs[0]
    call = f"{eq.id}({', '.join(f'{k}={v!r}' for k, v in kwargs.items())})"
    try:
        value = eqlib.probe(eq, **kwargs)
    except eqlib.EquationsError:
        raise
    except Exception as e:  # the function's own error is the answer for a bad argument
        print(f"FAIL probe: {call}: {type(e).__name__}: {e}")
        return 1
    print(f"{call} = {eqlib.value_text(value)}")
    return 0


def cmd_find(args):
    print("\n".join(eqlib.find_lines(args.terms, load_all(args.root))))
    return 0


def cmd_index(args):
    text = eqlib.index_markdown(eqlib.index_rows(load_all(args.root)))
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
        print(f"wrote {args.out}")
    else:
        print(text, end="")
    return 0


def cmd_page(args):
    warn_version()
    eqs = load_all(args.root, args.values, import_module=True)
    h, m = eqlib.write_page(eqs, args.out_dir, "equations", "Equations review: " + ", ".join(args.values or ["library"]))
    print(f"wrote {h} and {m.name} ({eqlib.status_line(eqs)})")
    return 0


def github_login():
    try:
        r = subprocess.run(["gh", "api", "user", "--jq", ".login"], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout.strip() if r.returncode == 0 and r.stdout.strip() else None


MARK = "# stamped via Claude Code, approved by the person at its permission prompt"  # the same text as tools/stamp.py


def mark_stamp(toml_path, line):
    """Append MARK to the `verified = "<line>"` line just written (the value, and so every parser of it, is unchanged)."""
    toml_path = Path(toml_path)
    target = f'verified = "{line}"'
    lines = toml_path.read_text(encoding="utf-8").split("\n")
    hits = [i for i, x in enumerate(lines) if x.strip() == target]
    if len(hits) != 1:
        raise eqlib.EquationsError(f"{toml_path.name}: could not mark the stamp {line!r}")
    lines[hits[0]] = lines[hits[0]].rstrip() + "  " + MARK
    toml_path.write_text("\n".join(lines), encoding="utf-8")


def cmd_stamp(args):
    via = bool(os.environ.get("CLAUDECODE"))
    if via and not args.approved_in_claude_code:
        print(eqlib.AGENT + ", or approves the exact command with --approved-in-claude-code at Claude Code's permission prompt")
        return 1
    env = {k: v for k, v in os.environ.items() if k != "CLAUDECODE"}  # the agent case is settled above
    who = args.who or github_login()
    if not who:
        print("refused: no GitHub login: run `gh auth login`, or pass --who <github-login>")
        return 1
    day = datetime.date.today().isoformat()
    chosen, problems = [], []
    for ref in args.refs:
        value, _, fn = ref.partition(":")
        fn = fn[3:] if fn.startswith("eq.") else fn
        try:
            eqs = load_all(args.root, [value])
        except SystemExit as e:
            problems.append(str(e))
            continue
        eq = next((e for e in eqs if e.fn == fn), None)
        if eq is None:
            problems.append(f"{ref}: no such equation")
            continue
        why = eqlib.stamp_refusal(eq, who, env=env)
        problems += [f"{ref}: {why}"] if why else []
        problems += [f"{ref}: {x}" for x in eqlib.lint_equation(eq, {e.id: e for e in load_all(args.root)})]
        chosen.append(eq)
    if problems:
        print("refused (nothing written):")
        for p in problems[:SHOWN]:
            print("  " + p)
        return 1
    for eq in chosen:
        line = eqlib.stamp_line(eq, who, day)
        eqlib.write_stamp(eq.toml, eq.fn, line)
        if via:
            mark_stamp(eq.toml, line)
    print(f"stamped {len(chosen)}" + (" (approved in Claude Code)" if via else "") + ": " + ", ".join(e.id for e in chosen))
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--root", type=Path, default=ROOT)
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("check")
    s.add_argument("values", nargs="*")
    s.add_argument("--log")
    s = sub.add_parser("new")
    s.add_argument("ref")
    s = sub.add_parser("lint")
    s.add_argument("targets", nargs="*")
    s.add_argument("--log")
    s.add_argument("--notes", action="store_true")
    s = sub.add_parser("dossier")
    s.add_argument("targets", nargs="*")
    s.add_argument("--out")
    s = sub.add_parser("probe")
    s.add_argument("id")
    s.add_argument("args", nargs="*")
    s = sub.add_parser("find")
    s.add_argument("terms", nargs="+")
    s = sub.add_parser("index")
    s.add_argument("--out")
    s = sub.add_parser("page")
    s.add_argument("values", nargs="*")
    s.add_argument("--out-dir", required=True)
    s = sub.add_parser("stamp")
    s.add_argument("--who")
    s.add_argument("--approved-in-claude-code", action="store_true",
                   help="inside Claude Code only: set by the command the person approved at the permission prompt")
    s.add_argument("refs", nargs="+")
    args = p.parse_args(argv)
    try:
        return {"check": cmd_check, "find": cmd_find, "index": cmd_index, "page": cmd_page, "stamp": cmd_stamp,
                "new": cmd_new, "lint": cmd_lint, "dossier": cmd_dossier, "probe": cmd_probe}[args.cmd](args)
    except eqlib.EquationsError as e:
        print(f"FAIL equations: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
