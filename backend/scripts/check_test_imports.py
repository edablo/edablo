#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""check_test_imports.py -- gate: a backend regression guard must load its module
through the PACKAGE, not as a top-level module (T1125 S5, KL-184).

THE TRAP, which has now cost two tickets. A test in backend/scripts/ puts
backend/ on sys.path and does `from filters_sql import ...`. That works -- until
the day someone adds a relative import to filters_sql.py, at which point the
module loads with no parent package and dies at import time:

    ImportError: attempted relative import with no known parent package

Two properties make it expensive out of proportion to its size. First,
py_compile cannot see it: the file is syntactically perfect, and only actually
RUNNING it reveals the failure -- so it lands as a red CI suite, not a failed
gate. Second, and worse, it lands on a commit that touched neither the test nor
the module's logic. T1125 added `from .observability.swallow import swallow` to
filters_sql.py to make a fallback loud, and broke a filter-operator test that had
been green for months. The author has no reason to look there.

KL-184 already stated the criterion. It was written down and the trap still fired,
which is the signal to stop documenting and fix the source -- hence this gate.

THE RULE. A test_*.py under backend/scripts/ may not import a module that lives
under backend/ by its bare name. Use the repo root on sys.path and
`from backend.<module> import ...`, the convention 57 of the 65 guards already
follow.

THE ONE EXEMPTION, and it is a real pattern rather than an escape hatch: a module
with a genuine second life as a standalone script cannot always be imported as
`backend.X`, so its test may try the package form FIRST and fall back to the bare
one. A file that imports the same module BOTH ways is doing exactly that and is
left alone (test_bulk_value_norm, test_automation_formula_catalog). A file that
only ever imports it bare is not defended -- it is just waiting.

Usage:
  check_test_imports.py [--root REPO] [files...]
Exit: 0 clean, 1 violations. With no files, scans every guard in backend/scripts.
Violations in files the caller did NOT name are printed as context but do not
block -- the same courtesy check_import_cycles extends, so one session's debt
cannot wedge every parallel session (KL-285).
"""

import ast
import os
import sys
import gate_root   # T1561: say WHICH tree was scanned


def _surface(backend_dir):
    """Names importable as `backend.<name>`: modules and sub-packages."""
    out = set()
    for entry in os.listdir(backend_dir):
        p = os.path.join(backend_dir, entry)
        if entry.endswith(".py") and entry != "__init__.py":
            out.add(entry[:-3])
        elif os.path.isdir(p) and os.path.exists(os.path.join(p, "__init__.py")):
            out.add(entry)
    return out


def _imports(path):
    """(bare backend modules imported, modules imported via the package)."""
    with open(path, encoding="utf-8") as f:
        tree = ast.parse(f.read(), filename=path)
    bare, viapkg = {}, set()
    for n in ast.walk(tree):
        names = []
        if isinstance(n, ast.ImportFrom):
            if n.level:
                continue                      # a relative import inside a test
            names = [(n.module or "", n.lineno)]
        elif isinstance(n, ast.Import):
            names = [(a.name, n.lineno) for a in n.names]
        for mod, lineno in names:
            head = mod.split(".")[0]
            if head == "backend":
                rest = mod.split(".")
                if len(rest) > 1:
                    viapkg.add(rest[1])
            else:
                bare.setdefault(head, lineno)
    return bare, viapkg


def check(repo, named, narrow):
    backend = os.path.join(repo, "backend")
    scripts = os.path.join(backend, "scripts")
    if not os.path.isdir(scripts):
        print("check_test_imports: no backend/scripts under %s" % repo, file=sys.stderr)
        return 2
    surface = _surface(backend)

    named_abs = {os.path.realpath(f) for f in named}
    mine, theirs = [], []
    for fn in sorted(os.listdir(scripts)):
        if not (fn.startswith("test_") and fn.endswith(".py")):
            continue
        path = os.path.join(scripts, fn)
        try:
            bare, viapkg = _imports(path)
        except Exception as e:
            print("check_test_imports: cannot parse %s (%s)" % (fn, e), file=sys.stderr)
            continue
        for mod, lineno in sorted(bare.items()):
            if mod not in surface or mod in viapkg:
                continue
            hit = "%s:%d  imports `%s` bare -> use `from backend.%s import ...`" % (
                os.path.join("backend", "scripts", fn), lineno, mod, mod)
            (mine if (not narrow or os.path.realpath(path) in named_abs)
             else theirs).append(hit)

    for h in theirs:
        print("  (elsewhere in the tree) " + h)
    if mine:
        print("TEST IMPORT GATE: %d guard(s) load a backend module as a top-level module"
              % len(mine))
        print("The day that module gains a relative import, the test dies at import")
        print("time with a message that names neither the test nor the change. KL-184.")
        for h in mine:
            print("  " + h)
        return 1
    print("check_test_imports: OK (%d guard(s) load through the package%s)"
          % (len([f for f in os.listdir(scripts)
                  if f.startswith("test_") and f.endswith(".py")]),
             "; %d pre-existing elsewhere" % len(theirs) if theirs else "")
          + gate_root.tag(repo))
    return 0


def main():
    args = sys.argv[1:]
    repo = os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
    narrow = "--narrow" in args
    files = []
    i = 0
    while i < len(args):
        if args[i] == "--root" and i + 1 < len(args):
            repo = args[i + 1]
            i += 2
            continue
        if not args[i].startswith("--"):
            files.append(args[i])
        i += 1
    return check(repo, files, narrow)


if __name__ == "__main__":
    sys.exit(main())
