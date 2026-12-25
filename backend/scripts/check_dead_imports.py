#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Ratchet against dead imports in the backend (T1181).

Why this exists: the 2026-08-26 audit cut 38 dead imports across ~25 backend
files -- and they had grown back since the audit before it. A clean-up without a
catch is work you redo every five weeks, so this is the catch.

What was dead was not random. Two SYSTEM clusters:

  * `psycopg2` / `pg_conf` imported in ten files that never touch either --
    residue from centralising connections in pg.py. The import states that the
    file opens its own connection. It does not, and a reader who believes it
    goes looking for a second connection pool that was retired long ago.
  * `effective_role` in six files whose gates moved to capabilities, with the
    comments beside them still claiming otherwise. A dead import next to a
    comment that lies is worse than either alone: it is a map to somewhere the
    code no longer goes.

WHAT THIS GATE MUST NOT DO is force the removal of a working re-export. Modules
like tenant_manager, router_baserow and rawdata_common import symbols in order
to hand them on -- `from .router_baserow import X` keeps working for every
consumer precisely because the import that looks dead is not. Those carry
`# noqa: F401`, and this gate honours the marker. pyflakes itself does NOT (it
has no noqa support at all -- that lives in flake8/ruff, neither of which is
installed here), which is exactly why this wrapper exists rather than a bare
`pyflakes backend/` in edablo-build-ok. Same principle as the
`edablo-lint-allow-*` markers in the style gates: an exception is legal, but it
has to be NAMED.

Marker placement: pyflakes reports every name of a parenthesised multi-line
import at the line the STATEMENT starts on, so one `# noqa: F401` on the opening
`from x import (` line covers the whole block -- which is how these facades are
already written.

Usage (edablo-lint passes the files it was given; edablo-build-ok sweeps all):
    check_dead_imports.py --root <repo-root>                  # whole backend
    check_dead_imports.py --root <repo-root> --narrow FILE...  # only these
    check_dead_imports.py --root <repo-root> --regen           # rebuild baseline

Exit: 0 = no file exceeds its baseline, 1 = at least one does.
"""

import argparse
import gate_root   # T1674
import collections
import os
import re
import subprocess
import sys

BASELINE_NAME = 'dead_imports_baseline.txt'
ALLOW_MARKER = 'noqa'
ALLOW_CODE = 'F401'

# pyflakes wording is stable across the 3.x line; anchored so a different
# message (undefined name, f-string, redefinition) is never counted here. Those
# are real findings too, but they are not this gate's subject and folding them
# in would make one number mean two things.
FINDING_RE = re.compile(r"^(?P<path>.+?):(?P<line>\d+):\d+: '(?P<name>.+?)' imported but unused$")
# The MIRROR of the rule above, and the reason this gate exists twice over: an
# import that is unused is dead weight, but a NAME THAT IS USED AND NEVER
# IMPORTED is a feature that raises NameError the first time someone reaches it.
# Nothing else in the backend catches it -- py_compile does not, the tests only
# cover what they call, and `check_dead_imports` is blind to it by construction.
# The frontend has had this since T117 (`no-undef`, "duchy po refaktorze"); the
# backend had no equivalent until a module split shipped seven files that used
# 28 names none of them imported, killing /api/pdf/record and silently emptying
# record headers in every PDF (T1179 S2).
# HARD rule, no baseline: the tree is at zero and stays there.
UNDEF_RE = re.compile(r"^(?P<path>.+?):(?P<line>\d+):\d+: undefined name '(?P<name>.+?)'$")
ALLOW_CODE_UNDEF = 'F821'


def _pyflakes(root, targets):
    """Raw pyflakes stdout lines, or None when the run itself failed."""
    try:
        proc = subprocess.run(
            [sys.executable, '-m', 'pyflakes'] + list(targets),
            cwd=root, capture_output=True, text=True,
        )
    except OSError as e:
        print('check_dead_imports: cannot run pyflakes (%s)' % e, file=sys.stderr)
        return None
    # pyflakes exits 1 when it has findings, which is normal here. Only a
    # missing module or a crash (no output at all on a non-empty target) is a
    # reason to stop -- silently reporting "clean" would turn this gate into
    # the stub it exists to prevent.
    # T2593: `python -m` on a missing module exits 1 too, the code of "findings", and
    # an empty answer then read as "OK". CI stops; a workstation is told it checked nothing.
    if 'No module named pyflakes' in proc.stderr:
        print('check_dead_imports: NOT CHECKED, pyflakes is not installed here '
              '(pip install pyflakes); CI runs it', file=sys.stderr)
        if os.environ.get('CI'):
            return None
        sys.exit(0)
    if proc.returncode not in (0, 1):
        print('check_dead_imports: pyflakes failed (rc=%d)\n%s'
              % (proc.returncode, proc.stderr.strip()), file=sys.stderr)
        return None
    return proc.stdout.splitlines()


def _parse(lines, regex, root):
    """[(relpath, lineno, name)] for the findings matching one pyflakes wording."""
    out = []
    for line in lines:
        m = regex.match(line)
        if m:
            out.append((os.path.relpath(m.group('path'), root) if os.path.isabs(m.group('path'))
                        else m.group('path'), int(m.group('line')), m.group('name')))
    return out


def _is_marked(root, relpath, lineno, cache, code=None):
    """True when the reported line carries `# noqa: <code>` (or a bare noqa)."""
    code = code or ALLOW_CODE
    if relpath not in cache:
        try:
            with open(os.path.join(root, relpath), encoding='utf-8', errors='replace') as fh:
                cache[relpath] = fh.read().splitlines()
        except OSError:
            cache[relpath] = []
    lines = cache[relpath]
    if not (1 <= lineno <= len(lines)):
        return False
    src = lines[lineno - 1]
    if ALLOW_MARKER not in src:
        return False
    # `# noqa` alone silences everything on the line, which is how a couple of
    # the E402-marked re-export blocks are written; `# noqa: F401` is the
    # explicit form and the one to prefer in new code.
    tail = src.split(ALLOW_MARKER, 1)[1]
    m = re.match(r'\s*:\s*([A-Z0-9, ]+)', tail)
    return (code in m.group(1)) if m else True


def scan(root, targets, lines=None):
    """{relpath: [(lineno, name), ...]} of UNMARKED dead imports."""
    if lines is None:
        lines = _pyflakes(root, targets)
    if lines is None:
        return None
    cache = {}
    per_file = collections.defaultdict(list)
    for relpath, lineno, name in _parse(lines, FINDING_RE, root):
        if not _is_marked(root, relpath, lineno, cache):
            per_file[relpath].append((lineno, name))
    return per_file


def scan_undefined(root, lines):
    """{relpath: [(lineno, name), ...]} of UNMARKED undefined names.

    Marked with `# noqa: F821` for the rare legitimate case (a name injected by
    machinery pyflakes cannot see). There is deliberately NO baseline file: the
    tree is at zero, and a name that does not exist is never technical debt to
    be paid down later -- it is a crash waiting for the first caller.
    """
    cache = {}
    per_file = collections.defaultdict(list)
    for relpath, lineno, name in _parse(lines, UNDEF_RE, root):
        if not _is_marked(root, relpath, lineno, cache, code=ALLOW_CODE_UNDEF):
            per_file[relpath].append((lineno, name))
    return per_file


def read_baseline(path):
    counts = {}
    if not os.path.exists(path):
        return counts
    with open(path, encoding='utf-8') as fh:
        for line in fh:
            line = line.strip()
            if not line or line.startswith('#'):
                continue
            rel, _, n = line.rpartition(' ')
            try:
                counts[rel.strip()] = int(n)
            except ValueError:
                continue
    return counts


def write_baseline(path, per_file):
    with open(path, 'w', encoding='utf-8') as fh:
        fh.write('# check_dead_imports.py baseline (T1181) -- DEBT, NOT PERMISSION.\n')
        fh.write('# One line per file: <path> <count of unmarked dead imports>.\n')
        fh.write('# A number may SHRINK (lock progress in with --regen); it must\n')
        fh.write('# never be raised by hand to push a commit through. A deliberate\n')
        fh.write('# re-export is marked `# noqa: F401` at its import instead and\n')
        fh.write('# never reaches this file.\n')
        for rel in sorted(per_file):
            if per_file[rel]:
                fh.write('%s %d\n' % (rel, len(per_file[rel])))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', required=True)
    ap.add_argument('--regen', action='store_true')
    ap.add_argument('--narrow', action='store_true',
                    help='check only the .py files given, not the whole backend')
    ap.add_argument('files', nargs='*')
    args = ap.parse_args()

    root = os.path.abspath(args.root)
    baseline_path = os.path.join(root, 'backend', 'scripts', BASELINE_NAME)

    if args.files and not args.narrow:
        # Without --narrow the file list was silently DROPPED and the whole tree
        # scanned instead. For a path under backend/ that is merely broader, but
        # for anything else it printed a confident OK having never opened the
        # file you named -- the same "green because it did not look" shape this
        # gate exists to prevent. Refuse instead of guessing which was meant.
        print('check_dead_imports: file arguments need --narrow; without it this '
              'gate always scans all of backend/ and would ignore what you named',
              file=sys.stderr)
        return 2

    if args.narrow:
        rels = []
        for f in args.files:
            rel = os.path.relpath(os.path.abspath(f), root)
            if rel.endswith('.py') and rel.startswith('backend' + os.sep):
                rels.append(rel)
        if not rels:
            # Say so out loud. A silent 0 here reads as "checked, clean" to
            # anyone watching edablo-lint scroll past, when it means the
            # opposite: this gate covers backend/*.py and saw none.
            print('check_dead_imports: no backend .py in this set -- nothing checked')
            return 0
        targets = rels
    else:
        # T1674: the sweep names `backend` as a literal path. When that directory is
        # not there, pyflakes reports nothing and the tail printed
        # "OK (0 unmarked dead import(s), all baselined)" -- the gate's own failure
        # mode (green because it did not look) turned on the gate itself.
        if not os.path.isdir(os.path.join(root, 'backend')):
            return gate_root.nothing_to_check(
                'check_dead_imports', root, 'no backend/ directory',
                'This gate covers backend/*.py and there is no backend/ here.',
                'Pass --root <repo>.')
        targets = ['backend']

    lines = _pyflakes(root, targets)
    if lines is None:
        return 1
    per_file = scan(root, targets, lines)

    # Undefined names first: an unused import is untidy, a missing one is a
    # NameError with a user on the other end. Reported even under --regen,
    # because there is no baseline to regenerate it into.
    undef = scan_undefined(root, lines)
    if any(undef.values()):
        total = sum(len(v) for v in undef.values())
        print('check_dead_imports: FAIL -- %d undefined name(s), and this rule has '
              'no baseline' % total)
        for rel in sorted(undef):
            if not undef[rel]:
                continue
            print('  %s  (%d)' % (rel, len(undef[rel])))
            for ln, nm in undef[rel][:12]:
                print('      %s:%d  %s' % (rel, ln, nm))
        print()
        # T1641: this sentence goes FIRST because it corrects the belief the
        # reader arrives with. Whoever just split a module has typically run
        # py_compile, watched the app import cleanly, and concluded "checked" --
        # so the gate has to answer that conclusion before explaining anything
        # else. It is printed on EVERY F821 hit, not only on many: the block
        # around it is already unconditional, the two real occurrences (T1179 S2,
        # T1533) were weeks apart so there is no wear from repetition, and the
        # claim is exactly as true for one typo'd name as for thirty-two.
        # Deliberately NOT printed for F401 below -- an import nobody uses is a
        # tidiness problem that py_compile genuinely does not speak to, and a
        # gate that says something not matching the situation teaches its reader
        # to skim.
        print('  py_compile passing and the whole application importing are NOT')
        print('  proof here: a module-level name is read only when its line RUNS.')
        print('  A name that is USED but never IMPORTED raises NameError the first')
        print('  time that line runs -- and if the caller wraps it in `except')
        print('  Exception`, it does not even crash, it just silently returns')
        print('  nothing (that is how T1179 S2 emptied every PDF record header).')
        print('  Import it from the module that defines it. If the import would')
        print('  invert the layering, do it INSIDE the function, the way')
        print('  pdf_record imports pdf_render. If the name really is injected by')
        print('  machinery pyflakes cannot see, mark the line `# noqa: F821`')
        print('  with the reason.')
        return 1

    if args.regen:
        # A narrow regen would drop every file it did not look at, so the
        # baseline is only ever rewritten from a full sweep.
        if args.narrow:
            print('check_dead_imports: --regen needs a full sweep, drop --narrow',
                  file=sys.stderr)
            return 1
        write_baseline(baseline_path, per_file)
        total = sum(len(v) for v in per_file.values())
        print('check_dead_imports: baseline written (%d file(s), %d import(s))'
              % (len([k for k in per_file if per_file[k]]), total))
        return 0

    baseline = read_baseline(baseline_path)
    over = []
    for rel in sorted(per_file):
        allowed = baseline.get(rel, 0)
        found = len(per_file[rel])
        if found > allowed:
            over.append((rel, found, allowed, per_file[rel]))

    if over:
        print('check_dead_imports: dead import(s) above baseline\n')
        for rel, found, allowed, items in over:
            print('  %s  (%d, baseline %d)' % (rel, found, allowed))
            for lineno, name in items:
                print('      %s:%d  %s' % (rel, lineno, name))
        print('')
        print('  Remove the import. If it is a deliberate re-export -- the module')
        print('  imports the symbol so others can do `from .<this> import <name>`')
        print('  -- mark the import line `# noqa: F401` with the reason, and the')
        print('  gate will honour it. For a parenthesised block the marker goes on')
        print('  the opening `from x import (` line and covers the whole block.')
        return 1

    shrunk = [rel for rel, n in baseline.items() if len(per_file.get(rel, [])) < n]
    total = sum(len(v) for v in per_file.values())
    msg = 'check_dead_imports: OK (%d unmarked dead import(s), all baselined)' % total
    if shrunk:
        msg += '\n  %d file(s) now below baseline -- lock it in: check_dead_imports.py --root . --regen' % len(shrunk)
    print(msg)
    return 0


if __name__ == '__main__':
    sys.exit(main())
