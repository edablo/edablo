#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""check_line_length.py -- T1635: a line nobody can review stops multiplying.

WHAT IT ASKS: not "is this file tidy" but "did this push add a line longer than
the threshold, in a file that did not already have that many". A per-file
ratchet: the number may shrink, never grow.

WHY 300, and the number is measured rather than chosen by taste. Across the
tracked tree (238311 lines of frontend/src js/jsx + backend py):
    p50  49    p90  85    p99 143
    >200 : 667 lines (0.280%)
    >300 : 137 lines (0.057%)
    >400 :  44          >500 : 23
300 is more than TWICE the 99th percentile, so it does not argue with ordinary
code at all -- at 200 the baseline would carry 667 entries and the eventual
migration would touch most of the widget tree. What 300 catches is the class the
ticket is about: a 658-character JSX call where changing one prop rewrites the
whole line in the diff, and `git blame` can only answer "this line changed",
never which attribute.

WHY A SEPARATE GATE and not eslint `max-len`: eslint has no per-file baseline, so
the rule would have to be error (137 instant failures) or warn (invisible among
the 93 exhaustive-deps warnings). It also would not cover backend .py at all --
`pdf_common.py` has one such line today.

THE MARKER IS NOT A COURTESY. Some lines get WORSE when broken: a long string, a
URL, a generated table. `frontend/src/components/IconPicker/iconTags.js` holds one
auto-generated line of 193745 characters and wrapping it would be vandalism. So an
exception exists -- and it costs a sentence, on the line before:
    // long-line-ok: <reason>      (js/jsx)
    # long-line-ok: <reason>       (py)
A marker with nothing after the colon is REFUSED, because "long-line-ok" alone is
a shrug, and the next reader needs to know whether the line is generated, a URL,
or somebody who did not feel like wrapping it.

Run: python3 backend/scripts/check_line_length.py --root <repo> [--regen] [--report] [files...]
Exit 0 = nothing above its baseline, 1 = a file went over, 2 = cannot answer.
"""
import argparse
import gate_root   # T1674
import os
import sys

LIMIT = 300
BASELINE_REL = 'backend/scripts/line_length_baseline.txt'
MARKER = 'long-line-ok:'
EXTS = ('.js', '.jsx', '.cjs', '.py')
SKIP_DIRS = {'node_modules', '.git', 'dist', '__pycache__', '.worktrees', 'build'}
# `frontend/scripts` is here because the 174 .cjs harnesses under it are the only
# large body of code in this repo that NO gate reads: eslint ignores `scripts/**`
# deliberately (they run under their own node globals), and this ratchet shipped
# with an extension list that happened to omit .cjs. Measured 2026-09-12 while
# adding a harness there: 2 files, 3 lines over the limit -- the cost of closing
# the hole is two baseline entries, which is why it is closed now rather than
# noted for later. (T1635 author, same session.)
ROOTS = (os.path.join('frontend', 'src'), os.path.join('frontend', 'scripts'), 'backend')


def targets(root, files):
    if files:
        # The named-file mode has to agree with the sweep about WHAT IS IN SCOPE.
        # It did not: `frontend/eslint.config.js` lives outside ROOTS, so a
        # per-file run reported it while `--regen` could never baseline it --
        # permanently red for anyone who linted it explicitly, and invisible to
        # everyone else. Measured the day this gate shipped, on this gate, by the
        # author (T1539). A file can now be red in one mode and green in the
        # other only if the two lists disagree, so they are the same list.
        # Widening ROOTS to cover config files at the repo's other levels is a
        # separate change: it needs its own measurement and its own baseline, not
        # a silent side effect of a bug fix.
        bases = [os.path.join(root, b) for b in ROOTS]
        out = []
        for f in files:
            a = os.path.abspath(f if os.path.isabs(f) else os.path.join(root, f))
            if not a.endswith(EXTS) or not os.path.isfile(a):
                continue
            if not any(a == b or a.startswith(b + os.sep) for b in bases):
                continue
            out.append(a)
        return out
    out = []
    for base in ROOTS:
        for dp, dn, fns in os.walk(os.path.join(root, base)):
            dn[:] = [d for d in dn if d not in SKIP_DIRS]
            for fn in fns:
                if fn.endswith(EXTS):
                    out.append(os.path.join(dp, fn))
    return sorted(out)


def scan(root, paths):
    """{rel: [(lineno, length)]} for lines over LIMIT that are NOT excused."""
    per = {}
    for p in paths:
        try:
            lines = open(p, encoding='utf-8', errors='replace').read().split('\n')
        # A file that will not open is not a long-line finding; the build and the
        # syntax gates are the ones that get to complain about it.
        # silent-ok: unreadable is not this gate's verdict
        except Exception:
            continue
        hits = []
        for i, ln in enumerate(lines):
            if len(ln) <= LIMIT:
                continue
            prev = lines[i - 1] if i else ''
            if MARKER in prev:
                reason = prev.split(MARKER, 1)[1].strip()
                if reason:
                    continue        # excused, with a sentence
                hits.append((i + 1, len(ln), 'MARKER WITHOUT A REASON'))
                continue
            hits.append((i + 1, len(ln), None))
        if hits:
            per[os.path.relpath(p, root)] = hits
    return per


def read_baseline(path):
    m = {}
    if not os.path.isfile(path):
        return m
    for line in open(path, encoding='utf-8'):
        t = line.strip()
        if not t or t.startswith('#'):
            continue
        parts = t.split(None, 1)
        if len(parts) == 2 and parts[0].isdigit():
            m[parts[1]] = int(parts[0])
    return m


def write_baseline(path, per):
    with open(path, 'w', encoding='utf-8') as fh:
        fh.write('# Lines longer than %d characters, per file (T1635).\n' % LIMIT)
        fh.write('# Format: <count> <path relative to the repo root>\n')
        fh.write('# This is DEBT, not permission: a file may drop below its number\n')
        fh.write('# (lock it in with --regen), never rise above it. A line that is\n')
        fh.write('# WORSE when broken -- a URL, a long string, a generated table --\n')
        fh.write('# takes `long-line-ok: <reason>` on the line before instead, and a\n')
        fh.write('# marker with no reason after the colon is refused.\n')
        for rel in sorted(per):
            fh.write('%d %s\n' % (len(per[rel]), rel))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', required=True)
    ap.add_argument('--regen', action='store_true')
    ap.add_argument('--report', action='store_true')
    ap.add_argument('files', nargs='*')
    a = ap.parse_args()
    root = os.path.abspath(a.root)
    baseline_path = os.path.join(root, BASELINE_REL)

    paths = targets(root, a.files)
    # T1669: a SWEEP (no file list) that finds nothing means the root is not a checkout --
    # reported by `unikatowe adresy` while wiring this gate into `edablo-worktree push`,
    # and confirmed here: `--root <empty dir>` printed 'OK (0 line(s) over 300, all
    # baselined)' and exited 0, with no tree tag to give the reader a clue. The named-file
    # branch below is a different case and stays as it is: there the caller chose the set,
    # an empty result is a real answer, and the line says so.
    if not a.files and not paths:
        return gate_root.nothing_to_check(
            'check_line_length', root, 'no .js/.jsx/.py file',
            'A sweep that finds no source file is a wrong root, not a clean tree.')
    if a.files and not paths:
        # Saying so out loud: an empty set exiting 0 is indistinguishable from a
        # clean one, and that confusion has cost this repo real regressions.
        print('check_line_length: no .js/.jsx/.py among the paths given -- nothing checked')
        return 0

    per = scan(root, paths)

    if a.regen:
        if a.files:
            print('check_line_length: --regen needs a full sweep, drop the file list',
                  file=sys.stderr)
            return 2
        write_baseline(baseline_path, per)
        print('check_line_length: baseline written (%d file(s), %d line(s) over %d)'
              % (len(per), sum(len(v) for v in per.values()), LIMIT))
        return 0

    if a.report:
        for rel in sorted(per, key=lambda r: -len(per[r])):
            print('  %4d  %s  (longest %d)' % (len(per[rel]), rel,
                                               max(h[1] for h in per[rel])))
        print('check_line_length: %d file(s), %d line(s) over %d'
              % (len(per), sum(len(v) for v in per.values()), LIMIT))
        return 0

    baseline = read_baseline(baseline_path)
    over, unreasoned = [], []
    for rel in sorted(per):
        for h in per[rel]:
            if h[2]:
                unreasoned.append((rel, h[0], h[1]))
        allowed = baseline.get(rel, 0)
        if len(per[rel]) > allowed:
            over.append((rel, len(per[rel]), allowed, per[rel]))

    if unreasoned:
        print('check_line_length: FAIL -- `%s` with nothing after the colon' % MARKER)
        for rel, ln, length in unreasoned:
            print('      %s:%d  (%d chars)' % (rel, ln, length))
        print()
        print('  The marker buys an exception and costs a sentence. Say WHY the line')
        print('  is better long -- generated, a URL, one long string -- so the next')
        print('  reader does not have to guess whether it was a decision.')
        return 1

    if not over:
        total = sum(len(v) for v in per.values())
        print('check_line_length: OK (%d line(s) over %d, all baselined)' % (total, LIMIT))
        return 0

    print('check_line_length: FAIL -- line(s) over %d above baseline\n' % LIMIT)
    for rel, found, allowed, hits in over:
        print('  %s  (%d, baseline %d)' % (rel, found, allowed))
        for ln, length, _ in hits[:8]:
            print('      %s:%d  %d chars' % (rel, ln, length))
    print()
    print('  A line this long loses the review: changing one argument rewrites the')
    print('  whole line in the diff, and `git blame` can only say that the line')
    print('  changed, never which part. Break it, or -- if breaking it makes it')
    print('  WORSE (a URL, one long string, a generated table) -- put')
    print('  `%s <reason>` on the line before.' % MARKER)
    return 1


if __name__ == '__main__':
    sys.exit(main())
