#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Ratchet against FUNCTIONS growing past the size where they stop being readable
(T1574, tail of T1483).

WHY THIS EXISTS WHEN check_file_size ALREADY DOES. The two gates are not one
threshold measured twice; they measure DIFFERENT OBJECTS, and the gap between
them is where the debt actually sits. Measured on 2026-09-07: `_pivot_aggregate`
is 466 lines and lives in `backend/router_pivot.py`, which is 842 lines -- BELOW
the file gate's watch line of 900, so that file is not merely green, it is not
counted at all. A 466-line function is invisible to a gate that asks about
files, and both numbers are correct. This is a gap in the UNIT, not in the
threshold, and no adjustment to the file gate closes it.

THE RULE. A function may not exceed max(WATCH, its baseline entry). Below WATCH
nobody is bookkeeping; above it, a function may shrink freely and may never
grow. A function that crosses WATCH for the first time is capped there until
somebody records it deliberately -- the point where the growth becomes a
decision instead of an accident.

WHAT IS COUNTED, stated because two honest counts of "how long is this function"
differ by more than you would expect. The number is SOURCE LINES from the
`def` / `function` / arrow line through the last line of the body: docstrings,
comments and JSX included, because that is what a reader scrolls. Python
DECORATORS ARE NOT counted (the span starts at `def`); for the three functions
this ticket named it makes no difference, and stating it stops the next reader
from hunting a five-line discrepancy in a gate that is behaving. Measured while
writing this: T1574 recorded `_chart_aggregate` as 360; by AST it is 355. The
ticket's number came from a different method, and the baseline holds the AST
one.

NESTED FUNCTIONS are reported separately, and an outer span still contains its
children -- a 400-line function holding a 350-line closure appears as both. Not
double counting to be corrected: shrinking the inner shrinks the outer, and
naming only the outer would hide where the mass is.

WHAT IT CANNOT DO, said here because a gate that oversells itself is worse than
none. "Shorter" is not "better factored". On the same day this was written, a
1012 -> 887 line split passed every gate in the tree, including a purpose-built
AST guard, and still shipped a regression: a cleanup zeroed an anchor that came
from a ref, so a legend opened once per page load. A length cap stops regrowth.
It cannot tell a real seam from lines moved next door, and it cannot see a
300-line function that is 300 lines of tangle.

Usage (normally invoked by edablo-lint, not by hand):
    check_function_size.py --root <repo-root> backend/foo.py src/components/Bar.jsx
    check_function_size.py --root <repo-root> --regen               # rebuild ALL
    check_function_size.py --root <repo-root> --regen backend/foo.py  # one file
    check_function_size.py --root <repo-root> --report              # whole picture

Naming no files means the WHOLE TREE, never "nothing to check" -- the same
answer check_file_size gives, because two gates standing next to each other in
edablo-lint must not resolve the same shape differently.

Exit: 0 = nothing over its cap, 1 = something is, 2 = the gate could not run (a
file could not be parsed, or the JS reader could not run). Two is a REFUSAL and
never means "clean": a parser that cannot read a file has not found zero long
functions in it.
"""

import argparse
import gate_root   # T1674
import ast
import json
import os
import subprocess
import sys

BASELINE_NAME = 'function_size_baseline.txt'
WATCH = 300          # below this, no bookkeeping at all
RED = 500            # long enough that nobody reads it in one sitting; reported, never silent

# Production code only, same reasoning (and same shape) as check_file_size:
# backend/scripts and frontend/scripts hold the gates and the regression guards,
# where a long function is a thorough guard rather than debt.
ROOTS = (('backend', ('.py',)), (os.path.join('frontend', 'src'), ('.js', '.jsx')))
SKIP_DIRS = {'scripts', '__pycache__', 'node_modules', '.worktrees'}
SPANS_CJS = os.path.join('frontend', 'scripts', 'lib', 'functionSpans.cjs')


class Refusal(Exception):
    """The gate could not answer. Never reported as a clean result."""


def rel_paths(root):
    for base, exts in ROOTS:
        top = os.path.join(root, base)
        for dirpath, dirs, names in os.walk(top):
            dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
            for n in names:
                if n.endswith(exts):
                    ap = os.path.join(dirpath, n)
                    yield ap, os.path.relpath(ap, root).replace(os.sep, '/')


def py_spans(abs_path):
    """[(qualname, lines)] for every def/async def, nested and methods included."""
    try:
        with open(abs_path, encoding='utf-8') as fh:
            tree = ast.parse(fh.read())
    except (OSError, UnicodeDecodeError, SyntaxError) as exc:
        raise Refusal('%s: %s' % (abs_path, exc))
    out = []

    def walk(node, trail):
        for child in ast.iter_child_nodes(node):
            here = trail
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                here = (trail + '.' + child.name) if trail else child.name
                # lineno is the `def`, not the first decorator -- see the
                # docstring; end_lineno is the last line of the body.
                out.append((here, child.end_lineno - child.lineno + 1))
            elif isinstance(child, ast.ClassDef):
                here = (trail + '.' + child.name) if trail else child.name
            walk(child, here)

    walk(tree, '')
    return out


def js_spans(root, abs_paths):
    """{abs_path: [(qualname, lines)]} via the espree sidecar.

    A failure here is a REFUSAL, never an empty result: "node is missing" and
    "this tree has no long functions" must not look the same to the caller.
    """
    if not abs_paths:
        return {}
    script = os.path.join(root, SPANS_CJS)
    if not os.path.isfile(script):
        raise Refusal('%s is missing -- cannot read JS/JSX at all' % SPANS_CJS)
    try:
        proc = subprocess.run(['node', script] + list(abs_paths),
                              capture_output=True, text=True, cwd=root)
    except OSError as exc:
        raise Refusal('cannot run node for the JS/JSX half: %s' % exc)
    if proc.returncode != 0:
        raise Refusal('the JS/JSX reader failed (exit %d): %s'
                      % (proc.returncode, (proc.stderr or '').strip()[:400]))
    out = {}
    for line in proc.stdout.splitlines():
        if not line.strip():
            continue
        rec = json.loads(line)
        if rec.get('error'):
            raise Refusal('%s does not parse: %s' % (rec['file'], rec['error']))
        out[rec['file']] = [(f['name'], f['lines']) for f in rec['functions']]
    missing = [p for p in abs_paths if p not in out]
    if missing:
        raise Refusal('the JS/JSX reader answered about %d of %d file(s); silent about %s'
                      % (len(out), len(abs_paths), ', '.join(missing[:3])))
    return out


def spans_for(root, pairs):
    """[(rel, qualname, lines)] for (abs, rel) pairs, both languages."""
    js = [ap for ap, rel in pairs if rel.endswith(('.js', '.jsx'))]
    js_by_path = js_spans(root, js)
    rows = []
    for ap, rel in pairs:
        got = js_by_path[ap] if ap in js_by_path else py_spans(ap)
        rows.extend((rel, name, n) for name, n in got)
    return rows


def key(rel, name):
    return '%s::%s' % (rel, name)


def load_baseline(path):
    caps = {}
    if not os.path.isfile(path):
        return caps
    with open(path, encoding='utf-8') as fh:
        for line in fh:
            line = line.strip()
            if not line or line.startswith('#'):
                continue
            n, _, k = line.partition(' ')
            try:
                caps[k.strip()] = int(n)
            except ValueError:
                continue
    return caps


HEADER = (
    '# Line counts for functions over %d lines (T1574).\n'
    '# Format: <lines> <path relative to repo root>::<qualified name>\n'
    '# A function may not exceed max(%d, its number here). Shrinking is free;\n'
    '# lock progress in with check_function_size.py --regen <the file you\n'
    '# shrank>. NAME THE FILE: a bare --regen rewrites every row, which quietly\n'
    '# freezes other sessions\' shrinkage into your commit (T1622/T1625).\n'
    '# Raising a number by hand to push a commit through is not a fix, it is\n'
    '# walking around the gate.\n'
    "# An entry at or below %d is DROPPED rather than lowered: max(%d, n) is %d\n"
    '# for every such n, so the number would bind nothing while reading as a limit.\n'
    '# A length cap is NECESSARY, not sufficient. It stops regrowth; it cannot\n'
    '# tell a real seam from lines moved next door.\n'
) % (WATCH, WATCH, WATCH, WATCH, WATCH)


def write_baseline(path, caps):
    # The directory is created rather than assumed. --regen used to die with an
    # unhandled FileNotFoundError wherever backend/scripts did not already exist
    # -- a stack trace in the place a verdict belongs, which is the same rule the
    # guards follow: a tool that cannot do its job says so, it does not crash.
    # It also hid a real hole: the gate's OWN tests ran --regen against temp
    # roots without that directory, so every one of them died, and the
    # assertions after them still passed -- a MISSING baseline fails an oversized
    # file exactly as a stale one does (KL-792, found by another session).
    os.makedirs(os.path.dirname(path) or '.', exist_ok=True)
    with open(path, 'w', encoding='utf-8') as fh:
        fh.write(HEADER)
        for k in sorted(caps):
            fh.write('%d %s\n' % (caps[k], k))


def regen(root, baseline_path, only):
    """Rebuild the baseline; with `only`, rebuild just those files' entries.

    The per-file form exists because a full --regen freezes the WHOLE tree at
    one instant, and with several sessions in flight that quietly locks in
    somebody else's growth along with your shrinkage. Narrow it or edit your own
    line by hand; both are honest, a blanket --regen at the wrong moment is not.
    """
    caps = load_baseline(baseline_path) if only else {}
    pairs = [(ap, rel) for ap, rel in rel_paths(root) if not only or rel in only]
    if only:
        for rel in only:
            for k in [k for k in caps if k.startswith(rel + '::')]:
                del caps[k]
    for rel, name, n in spans_for(root, pairs):
        if n > WATCH:
            caps[key(rel, name)] = n
    # Entries at or below the floor bind nothing; dropping them is the point.
    caps = {k: v for k, v in caps.items() if v > WATCH}
    write_baseline(baseline_path, caps)
    red = sorted(k for k in caps if caps[k] > RED)
    print('check_function_size: baseline rebuilt -- %d function(s) over %d lines, %d over %d%s'
          % (len(caps), WATCH, len(red), RED,
             (' (%d file(s) named)' % len(only)) if only else ' -- WHOLE TREE'))
    for r in red:
        print('    still RED: %s (%d)' % (r, caps[r]))
    return 0


def report(root, baseline):
    pairs = list(rel_paths(root))
    rows = spans_for(root, pairs)
    over = sorted(((n, key(rel, name)) for rel, name, n in rows if n > WATCH), reverse=True)
    breached = 0
    print('check_function_size: %d function(s) in %d file(s) read; %d over %d lines'
          % (len(rows), len(pairs), len(over), WATCH))
    # Every breach gets its own line, without a limit: truncating the LIST would
    # turn "twelve problems" into "three problems and no way to know".
    for n, k in over:
        cap = max(WATCH, baseline.get(k, WATCH))
        flag = '  RED' if n > RED else ''
        print('  %5d  %-72s cap %5d (%+d)%s' % (n, k, cap, cap - n, flag))
        if n > cap:
            breached += 1
    live = {key(rel, name) for rel, name, _n in rows}
    dead = []
    for k in sorted(baseline):
        if k not in live:
            dead.append((k, baseline[k], 'no such function now (deleted, renamed, or moved)'))
        else:
            now = dict(((key(rel, nm), n) for rel, nm, n in rows))[k]
            if now <= WATCH:
                dead.append((k, baseline[k], 'now %d lines, at or below the %d line floor' % (now, WATCH)))
    if dead:
        print('check_function_size: %d dead baseline entr%s -- the number binds nothing:'
              % (len(dead), 'y' if len(dead) == 1 else 'ies'))
        for k, n, why in dead:
            print('    %-72s entry says %d, %s' % (k, n, why))
    return 1 if breached else 0


def resolve(root, path):
    if os.path.isabs(path):
        return path
    here = os.path.abspath(path)
    if os.path.isfile(here):
        return here
    return os.path.abspath(os.path.join(root, path))


def in_scope(rel):
    # Directory AND extension. Checking only the directory let any other file
    # type under frontend/src reach the parsers -- measured 2026-09-10 on an
    # UNMODIFIED tree: `edablo-lint frontend/src/index.css` came back
    # "REFUSED -- unterminated string literal (line 3)" with exit 2, because a
    # stylesheet was handed to the JS/Python span reader. Exit 2 means "I could
    # not read what I was asked about", which is the right answer to the wrong
    # question here: the file was never in this gate's scope. The refusal is
    # worse than noise -- it makes edablo-lint fail for anyone editing a
    # stylesheet, and the way past a gate that fails for no reason is to stop
    # running it. Found while adding a CSS token in T1603.
    for base, exts in ROOTS:
        if rel.startswith(base.replace(os.sep, '/') + '/') and rel.endswith(exts):
            return not any(('/%s/' % d) in ('/' + rel) for d in SKIP_DIRS)
    return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', required=True)
    ap.add_argument('--regen', action='store_true')
    ap.add_argument('--report', action='store_true')
    # T1800: the machine-readable half. One over-cap entry per line,
    # "<file>::<name>\t<lines>\t<cap>", and exit 0 WHATEVER it finds -- the
    # caller decides what an entry means. ci_size_ratchet.sh compares this set
    # between two trees, and parsing the human report instead would tie a CI
    # gate to the wording of an explanation (ci_orphan_ratchet.sh made the same
    # call for --orphans-porcelain, for the same reason).
    ap.add_argument('--porcelain', action='store_true')
    ap.add_argument('files', nargs='*')
    args = ap.parse_args()

    root = os.path.abspath(args.root)
    baseline_path = os.path.join(root, 'backend', 'scripts', BASELINE_NAME)
    try:
        if args.regen:
            only, rejected = set(), []
            for f in args.files:
                rel = os.path.relpath(resolve(root, f), root).replace(os.sep, '/')
                (only.add(rel) if in_scope(rel) else rejected.append(f))
            if rejected and not only:
                # T1625 (T1622's twin, same mechanic in the other ratchet):
                # dropping these silently leaves `only` empty, and an empty
                # `only` means WHOLE TREE -- so a typo in a path rewrites every
                # row while the message reads as if it did what was asked.
                # Measured 2026-09-07: `--regen README.md` changed four rows,
                # among them TableGridModals 464 -> 439, which the caller had
                # neither named nor touched.
                print('check_function_size: --regen was given %d path(s) and none of them is '
                      'a file this gate bookkeeps: %s' % (len(rejected), ', '.join(rejected)),
                      file=sys.stderr)
                print('  Refusing rather than falling back to a whole-tree rebuild, which is '
                      'not what you asked for.', file=sys.stderr)
                return 2
            for f in rejected:
                print('check_function_size: ignoring %s -- not a file this gate bookkeeps' % f)
            return regen(root, baseline_path, only)

        baseline = load_baseline(baseline_path)
        if args.report:
            return report(root, baseline)

        # No files named means the WHOLE TREE, never "nothing". A gate that
        # answers an empty list with a green verdict is how a file grows twice
        # with a green line in the commit message each time (T1608, measured on
        # check_file_size the same day this landed). The sibling gate resolves
        # it the same way, on purpose: two gates side by side in edablo-lint
        # must not answer the same shape differently.
        whole_tree = not args.files
        if whole_tree:
            pairs = list(rel_paths(root))
            # T1674: a sweep reaching no candidate file is a wrong root, not a tree
            # without functions. The verdict said "OK (0 function(s) in 0 file(s)
            # checked, 0 baselined, whole tree)" -- three earned-looking zeros and
            # the words "whole tree", about a tree never walked.
            if not pairs:
                return gate_root.nothing_to_check(
                    'check_function_size', root, 'no backend/ or frontend/src file',
                    'This gate sweeps %s. Neither is here, so the root is not a checkout.'
                    % ' and '.join(b for b, _e in ROOTS),
                    'A real sweep of this repo reaches 16,380 functions in 908 files.')
        else:
            pairs = []
            for f in args.files:
                ap_ = resolve(root, f)
                if not os.path.isfile(ap_):
                    continue
                rel = os.path.relpath(ap_, root).replace(os.sep, '/')
                if in_scope(rel):
                    pairs.append((ap_, rel))
        if not pairs and not whole_tree:
            print('check_function_size: no backend .py or frontend/src .js/.jsx in this set '
                  '-- nothing checked')
            return 0

        rows = spans_for(root, pairs)
    except Refusal as exc:
        print('check_function_size: REFUSED -- %s' % exc)
        print('    This is not a clean result. The gate could not read what it was asked about.')
        return 2

    bad = []
    improved = []
    for rel, name, n in rows:
        k = key(rel, name)
        cap = max(WATCH, baseline.get(k, WATCH))
        if n > cap:
            bad.append((k, n, cap, k not in baseline))
        elif k in baseline and n < baseline[k]:
            improved.append((k, n, baseline[k]))

    if args.porcelain:
        for k, n, cap, _is_new in sorted(bad):
            print('%s\t%d\t%d' % (k, n, cap))
        return 0

    for k, n, cap, is_new in sorted(bad, key=lambda r: -r[1]):
        print('check_function_size: %s -- %d lines, cap %d (+%d)' % (k, n, cap, n - cap))
        if is_new:
            print('    This function just crossed %d lines. Split it, or record the size'
                  '\n    deliberately: check_function_size.py --regen <that file>.' % WATCH)
        else:
            print('    It may shrink freely and may never grow. Split it, or lock in a'
                  '\n    smaller number after shrinking (--regen <that file>).')
    if bad:
        print('\nA length cap is NECESSARY, not sufficient: it stops regrowth, it cannot')
        print('tell a real seam from lines moved next door. Measure the seam -- what the')
        print('block reads from its surroundings, and what reads it back.')
        return 1

    for k, n, was in improved:
        print('check_function_size: %s is down to %d (baseline %d) -- lock it in with '
              'check_function_size.py --regen <that file>' % (k, n, was))
    print('check_function_size: OK (%d function(s) in %d file(s) checked, %d baselined%s)'
          % (len(rows), len(pairs), len(baseline), ', whole tree' if whole_tree else ''))
    return 0


if __name__ == '__main__':
    sys.exit(main())
