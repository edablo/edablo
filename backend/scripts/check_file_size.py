#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Ratchet against files growing back past the size where they stop being readable
(T1179 S8).

WHY A GATE AND NOT A RULE. "One RED file, one session" has been the practice for
a while and it was MEASURED not to hold. The 2026-07-23 audit found 3 files over
1500 lines; all three were split. The 2026-08-26 audit found 7 -- including the
same TableGrid.jsx, which came out of T216 at 1219 and was back at 1693 five
weeks and 56 commits later. Nothing stood between a 1400-line file and its next
+30 lines, so the debt regrew exactly where it had been removed. The rule is
reactive by construction; this is the part that is not.

WHAT IT CANNOT DO, stated here because a gate that oversells itself is worse than
none. A line count cannot tell a split that improved the code from one that moved
lines into a component taking 113 props (measured in S6: extracting TableGrid's
dialogs cost roughly one prop per three lines moved). It also cannot see a file
that is 800 lines of tangle. The threshold is NECESSARY, not SUFFICIENT: it stops
regrowth, and a human still decides whether a seam is real.

THE RULE. A file may not exceed max(WATCH, its baseline). Below WATCH nobody is
bookkeeping; above it, a file may shrink freely and may never grow. A file that
crosses WATCH for the first time is capped there until somebody records it
deliberately -- which is the point where the growth becomes a decision instead of
an accident.

RED files are reported separately even when they are inside their baseline, so
"still over 1500" stays visible as debt rather than quietly accepted. How many
there are is a question for `--report`, which lists them; it was one when this
was written and zero on 2026-09-07. [T1487: a docstring that states a COUNT
goes stale in silence, and the reader believes it instead of running --report.]

Usage (normally invoked by edablo-lint, not by hand):
    check_file_size.py --root <repo-root> backend/foo.py src/components/Bar.jsx
    check_file_size.py --root <repo-root> --regen      # rebuild baseline
    check_file_size.py --root <repo-root> --report     # show the whole picture

Exit: 0 = no file exceeds its cap, 1 = at least one does.
"""

import argparse
import gate_root   # T1674
import os
import sys

BASELINE_NAME = 'file_size_baseline.txt'
WATCH = 900          # below this, no bookkeeping at all
RED = 1500           # the audit's "unreadable" threshold; reported, never silent

# Production code only. backend/scripts holds the gates and the regression
# guards -- a long guard is a thorough guard, not debt -- and frontend/scripts
# is the same. Excluded on purpose rather than baselined into noise.
ROOTS = (('backend', ('.py',)), (os.path.join('frontend', 'src'), ('.js', '.jsx')))
SKIP_DIRS = {'scripts', '__pycache__', 'node_modules', '.worktrees'}


def rel_paths(root):
    for base, exts in ROOTS:
        top = os.path.join(root, base)
        for dirpath, dirs, names in os.walk(top):
            dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
            for n in names:
                if n.endswith(exts):
                    ap = os.path.join(dirpath, n)
                    yield ap, os.path.relpath(ap, root).replace(os.sep, '/')


def count(abs_path):
    try:
        with open(abs_path, encoding='utf-8') as fh:
            # The licence line (T2368, spdx_headers.py) is in every file and is not growth.
            return sum(1 for line in fh if 'SPDX-License-Identifier:' not in line)
    except (OSError, UnicodeDecodeError):
        return 0


def resolve(root, path):
    """Absolute path for an argument, whatever directory the caller ran from.

    edablo-lint does `cd frontend` before invoking the ratchets and passes paths
    relative to THAT; a human runs from the repo root. Resolving only against
    --root made every edablo-lint argument miss os.path.isfile and get skipped
    in silence -- a gate that reported OK on a file it never opened (T1177).
    """
    if os.path.isabs(path):
        return path
    here = os.path.abspath(path)
    if os.path.isfile(here):
        return here
    return os.path.abspath(os.path.join(root, path))


def load_baseline(path):
    counts = {}
    if not os.path.isfile(path):
        return counts
    with open(path, encoding='utf-8') as fh:
        for line in fh:
            line = line.strip()
            if not line or line.startswith('#'):
                continue
            n, _, rel = line.partition(' ')
            try:
                counts[rel.strip()] = int(n)
            except ValueError:
                continue
    return counts


def in_scope(rel):
    """Would rel_paths() ever yield this path? Same two rules, asked of one path
    -- so `--regen` can tell "not a file this gate bookkeeps" from "nothing named",
    which are different answers with very different consequences."""
    if not any(rel.startswith(b.replace(os.sep, '/') + '/') for b, _e in ROOTS):
        return False
    if not rel.endswith(tuple(e for _b, exts in ROOTS for e in exts)):
        return False
    return not any(('/%s/' % d) in ('/' + rel) for d in SKIP_DIRS)


def regen(root, baseline_path, only=None):
    """Rebuild the baseline; with `only`, rebuild JUST those files' entries.

    T1622: this used to take no files at all. `main` accepted a pathspec, called
    regen before ever looking at it, and the pathspec vanished -- so
    `--regen my_file.py` rewrote every row in the tree. Measured on 2026-09-07:
    one session ran it for a single file, got "20 file(s)", and found eight
    changed rows of which SEVEN were other sessions' shrinkage, silently frozen
    into their commit. When one of those numbers later turns out wrong, the red
    lands on whoever committed it, not on whoever changed it, and they have no
    way to guess where it came from.

    The per-file form is therefore the honest one: it rebuilds your row and
    leaves everybody else's alone. A blanket rebuild is still available and still
    legitimate at a quiet moment -- it just says out loud that it freezes the
    whole tree in whatever state it happens to be in.

    Shape borrowed deliberately from check_function_size.regen, which has had it
    since T1574 and explains the same reasoning: one mechanic, two ratchets.
    """
    caps = load_baseline(baseline_path) if only else {}
    for rel in (only or ()):
        caps.pop(rel, None)           # recompute, never merge onto a stale row
    for ap, rel in rel_paths(root):
        if only and rel not in only:
            continue
        n = count(ap)
        if n > WATCH:
            caps[rel] = n
    # Rows at or below the floor bind nothing; dropping them is the point.
    caps = {k: v for k, v in caps.items() if v > WATCH}
    with open(baseline_path, 'w', encoding='utf-8') as fh:
        fh.write('# Line counts for files over %d lines (T1179 S8).\n' % WATCH)
        fh.write('# Format: <lines> <path relative to repo root>\n')
        fh.write('# A file may not exceed max(%d, its number here). Shrinking is\n' % WATCH)
        fh.write('# free; lock progress in with check_file_size.py --regen <the file\n')
        fh.write('# you shrank>. NAME THE FILE: a bare --regen rewrites every row,\n')
        fh.write('# which quietly freezes other sessions\' shrinkage into your commit\n')
        fh.write('# (T1622 -- measured: 7 of 8 changed rows belonged to somebody else).\n')
        fh.write('# Raising a number by hand to push a commit through is not a fix,\n')
        fh.write('# it is walking around the gate.\n')
        fh.write('# A count is NECESSARY, not sufficient: it stops regrowth, it cannot\n')
        fh.write('# tell a real seam from one that moved lines into a 113-prop component.\n')
        for rel in sorted(caps):
            fh.write('%d %s\n' % (caps[rel], rel))
    red = sorted(r for r in caps if caps[r] > RED)
    print('check_file_size: baseline rebuilt -- %d file(s) over %d lines, %d over %d%s'
          % (len(caps), WATCH, len(red), RED,
             (' (%d file(s) named)' % len(only)) if only else ' -- WHOLE TREE'))
    for r in red:
        print('    still RED: %s (%d)' % (r, caps[r]))
    return 0


def report(root, baseline):
    rows = sorted(((count(ap), rel) for ap, rel in rel_paths(root)), reverse=True)
    over = [(n, r) for n, r in rows if n > WATCH]
    breached = 0
    print('check_file_size: %d file(s) over %d lines' % (len(over), WATCH))
    for n, r in over:
        cap = max(WATCH, baseline.get(r, WATCH))
        flag = '  RED' if n > RED else ''
        room = cap - n
        print('  %5d  %-58s cap %5d (%+d)%s' % (n, r, cap, room, flag))
        if room < 0:
            breached += 1
    # T1505: an entry whose file has since dropped to or below WATCH names a cap
    # that cannot bind -- max(WATCH, n) is WATCH for every n <= WATCH -- and it is
    # invisible in the listing above, which by construction shows only files OVER
    # the watch line. So the one place a reader would look for this drift is the one
    # place that cannot show it: measured on help/registry.js, which sat at 815 with
    # a 934 entry from before a split, i.e. 34 lines of regrowth nobody would notice
    # (34, not 119 -- the floor is WATCH, a fact easy to get wrong when reading the
    # numbers alone). A missing file counts too: its entry describes nothing at all.
    #
    # Printed WITHOUT a parenthesised signed number on purpose: edablo-build-ok
    # selects lines from this report by exactly that shape, so a new section wearing
    # it would be read as a cap breach.
    dead = []
    for rel in sorted(baseline):
        ap = os.path.join(root, rel)
        if not os.path.exists(ap):
            dead.append((rel, baseline[rel], 'the file is gone'))
        else:
            now = count(ap)
            if now <= WATCH:
                dead.append((rel, baseline[rel], 'now %d lines, at or below the %d line floor' % (now, WATCH)))
    if dead:
        print('check_file_size: %d dead baseline entr%s -- the number here binds nothing:'
              % (len(dead), 'y' if len(dead) == 1 else 'ies'))
        for rel, n, why in dead:
            print('    %-58s entry says %d, %s' % (rel, n, why))
    # The exit code is untouched by the section above: a dead entry is bookkeeping
    # slack, not a file over its cap, and this verdict means the latter.

    # T1482: --report used to return 0 unconditionally, which contradicted this
    # file's own "Exit: 0 = no file exceeds its cap, 1 = at least one does" and
    # made the verdict unusable to any caller that asked the shell instead of
    # reading the text. Two files sat over their caps for six days behind that
    # zero. The PRINTED LINES are deliberately untouched: edablo-build-ok parses
    # them (it matches the trailing "(-N)"), so a reflow here would silence the
    # post-deploy Size: line without anybody noticing.
    return 1 if breached else 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', required=True)
    ap.add_argument('--regen', action='store_true')
    ap.add_argument('--report', action='store_true')
    ap.add_argument('--porcelain', action='store_true')   # T1800 -- see the twin gate
    ap.add_argument('files', nargs='*')
    args = ap.parse_args()

    root = os.path.abspath(args.root)
    baseline_path = os.path.join(root, 'backend', 'scripts', BASELINE_NAME)
    if args.regen:
        only, rejected = set(), []
        for f in args.files:
            rel = os.path.relpath(resolve(root, f), root).replace(os.sep, '/')
            (only.add(rel) if in_scope(rel) else rejected.append(f))
        if rejected and not only:
            # T1622: silently dropping these would leave `only` empty, and an
            # empty `only` means WHOLE TREE -- so a typo in a path would rewrite
            # every row while looking like it did what was asked.
            print('check_file_size: --regen was given %d path(s) and none of them is a '
                  'file this gate bookkeeps: %s' % (len(rejected), ', '.join(rejected)),
                  file=sys.stderr)
            print('  Refusing rather than falling back to a whole-tree rebuild, which is '
                  'not what you asked for.', file=sys.stderr)
            return 2
        for f in rejected:
            print('check_file_size: ignoring %s -- not a file this gate bookkeeps' % f)
        if not args.files:
            print('check_file_size: --regen with NO file named rebuilds every row, which '
                  'freezes the whole tree as it stands right now -- other sessions\' '
                  'shrinkage included. Name the file you shrank to touch only its row.')
        return regen(root, baseline_path, only)

    baseline = load_baseline(baseline_path)
    if args.report:
        return report(root, baseline)

    # T1608: NO FILES USED TO MEAN NO CHECK. This loop iterated `args.files`, so
    # `check_file_size.py --root .` walked an empty list, printed nothing and
    # exited 0 -- a green that had looked at nothing, indistinguishable from a
    # green that had looked at everything. It cost a real regression: a commit
    # reported "check_file_size OK" from this form while the file it was about
    #  had grown 1292 -> 1318, and another session found the growth by hand.
    # With no arguments the honest reading of `--root .` is "check the root", so
    # that is what it does now: every candidate file under ROOTS.
    if args.files:
        targets = []
        for f in args.files:
            ap_ = resolve(root, f)
            if os.path.isfile(ap_):
                targets.append((ap_, os.path.relpath(ap_, root).replace(os.sep, '/')))
    else:
        targets = list(rel_paths(root))
        # T1674: a sweep that reaches no candidate file is a wrong root. Until now
        # it printed "OK (0 file(s) checked, 0 baselined, whole tree)" -- the words
        # "whole tree" over a tree that was never walked.
        if not targets:
            return gate_root.nothing_to_check(
                'check_file_size', root, 'no backend/ or frontend/src file',
                'This gate sweeps %s. Neither is here, so the root is not a checkout.'
                % ' and '.join(b for b, _e in ROOTS),
                '"whole tree" in the OK line would have named a tree never walked.')

    bad, improved, checked = [], [], 0
    for ap_, rel in targets:
        # T2070: ONE scope rule for checking and for --regen. This loop used to test
        # the directory and SKIP_DIRS but not the extension, so a data file named
        # explicitly (backend/ai_docs/examples.json, by the push gate) was capped at
        # 900 lines while --regen refused to record it as "not a file this gate
        # bookkeeps" -- a cap with no way to lift it except --no-gates.
        if not in_scope(rel):
            continue
        checked += 1
        n = count(ap_)
        cap = max(WATCH, baseline.get(rel, WATCH))
        if n > cap:
            bad.append((rel, n, cap))
        elif rel in baseline and n < baseline[rel]:
            improved.append((rel, n, baseline[rel]))

    if args.porcelain:
        for rel, n, cap in sorted(bad):
            print('%s\t%d\t%d' % (rel, n, cap))
        return 0

    for rel, n, cap in bad:
        print('check_file_size: %s -- %d lines, cap %d (+%d)' % (rel, n, cap, n - cap))
        if cap == WATCH and rel not in baseline:
            print('    This file just crossed %d lines. Split it, or record the size'
                  '\n    deliberately with check_file_size.py --regen.' % WATCH)
        else:
            print('    It may shrink freely and may never grow. Split it, or lock in a'
                  '\n    smaller number after shrinking (check_file_size.py --regen).')
    if bad:
        print('\nA size cap is NECESSARY, not sufficient: it stops regrowth, it cannot')
        print('tell a real seam from one that only moves lines. Measure the seam --')
        print('what the block reads from above (its parameters) and whether it reads')
        print('anything defined BELOW it, which cannot be passed at all.')
        return 1

    for rel, n, was in improved:
        print('check_file_size: %s is down to %d (baseline %d) -- lock it in with '
              'check_file_size.py --regen %s' % (rel, n, was, rel))
    # T1608: say what was looked at. A green with no count cannot be told apart
    # from a green that checked nothing -- the same conclusion T1597 reached for
    # the six token gates, and the reason this one went unnoticed for so long.
    print('check_file_size: OK (%d file(s) checked, %d baselined%s)'
          % (checked, len(baseline), '' if args.files else ', whole tree'))
    return 0


if __name__ == '__main__':
    sys.exit(main())
