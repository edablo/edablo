#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Ratchet against off-scale icon sizes in the frontend (T956).

Why this exists: `size={N}` on a lucide icon was picked per call site, so the
app carries eleven values in the 8-18 px band (13 x350, 12 x287, 14 x286,
11 x116, 16 x101, 15 x82, 18 x30, 17 x18, 10 x13, 9 x8, 8 x1). The raw count is
NOT the defect -- FilePreviewModal legitimately draws file-type previews at 48,
56 and 64. The defect is narrower: SAME ROLE, DIFFERENT SIZE, side by side.

The chrome scale, assigned by role rather than by taste:

    16   topbar / app chrome (the 52 px band)
    14   toolbars, in-row actions, menu items
    12   markers inside text, chips, badges

Why these three and not four: the steps 12 -> 14 -> 16 are +17% / +14%, which
the eye reads as deliberate hierarchy. The steps 13 -> 14 -> 15 are +8% / +7%,
which reads as noise. 13 and 15 go away because they are indistinguishable from
14, not because they look bad.

**Anything >= 18 px is OUT OF SCOPE and never counted.** Those are illustrations
-- empty states, file-type previews, avatars, WidgetPickerPanel tiles -- and
they are meant to be sized for their box, not snapped to a chrome ladder.

TWO RULES THIS GATE DOES NOT HAVE, both on purpose:

  * No hard rule. The radius gate (T958) could key one on `bg-popover`, a token
    that literally means "floating surface". Icons have no such token: the role
    of an icon lives in the row it sits in, which is not visible to a text
    scan. Everything here is a ratchet.

  * No check for the LABEL rule. An icon paired with a text label takes its size
    from the LABEL, not from the band -- which is why the Publish pill
    (MonitorUp 13 next to text-[11px]) and the ViewAs segmented pill (Globe /
    Eye / SquarePen 13) are correct at 13 and were deliberately left alone in
    S1. That rule was found by reading the markup and it stays with the human,
    in INSTRUKCJA.md. A gate that ignored it would have "fixed" a 13 px icon to
    16 next to 11 px text, i.e. produced the regression it was meant to prevent.

Sizes under 11 px are reported with a sharper label than the rest. They are not
decoration -- AlertTriangle, Lock, Link2Off, SortDesc and CheckCircle2 all carry
meaning at 9 or 10 px, where nobody can read them. They are named as debt rather
than swept, because fixing them is a judgement about each tight row they sit in,
not one search-and-replace. `size={11}` is deliberately NOT in that group: it is
one pixel off the scale, and there are enough of them that calling them
unreadable would drain the word of meaning.

Usage (normally invoked by edablo-lint, not by hand):
    check_icon_sizes.py --root <repo-root> src/components/Foo.jsx ...
    check_icon_sizes.py --root <repo-root> --regen      # rebuild baseline

Exit: 0 = no file exceeds its baseline, 1 = at least one does.
"""

import argparse
import os
import re
import subprocess
import sys

BASELINE_NAME = 'icon_sizes_baseline.txt'
ALLOW_MARKER = 'edablo-lint-allow-icon-size'

# Bare `size={N}`, deliberately NOT anchored to the component tag: in multi-line
# JSX the tag sits on an earlier line, and requiring it on the same line would
# undercount -- so a later reformat could push a file over a baseline it never
# actually changed. A numeric literal only, so `size={iconSize}` is skipped
# (nothing to check, and the variable is defined somewhere this scan cannot see).
SIZE_RE = re.compile(r'\bsize=\{(\d+)\}')

ON_SCALE = {12, 14, 16}
# >= this is an illustration (empty state, file preview, avatar), not chrome.
ILLUSTRATION_MIN = 18
# Below this an icon carrying meaning cannot be read. Deliberately 11 and not
# 12: `size={11}` is one pixel off the scale, not illegible, and there are ~116
# of them -- calling those unreadable would cry wolf and make the label useless
# for the ~24 icons that really are 8, 9 or 10 px.
LEGIBLE_MIN = 11

ROLES = [
    ('16', 'topbar / app chrome (the 52 px band)'),
    ('14', 'toolbars, in-row actions, menu items'),
    ('12', 'markers inside text, chips, badges'),
    ('>= 18', 'illustration -- not counted, size it for its box'),
]


def strip_comments(lines):
    """Blank out // and /* */ comments while preserving line numbering.

    Same deliberately naive approach as check_color_tokens.py /
    check_radius_tokens.py: it does not track string literals, so a `//` inside
    a quoted string ends that line early. The direction is safe -- it can hide a
    size, never invent one.
    """
    out = []
    in_block = False
    for src in lines:
        kept = ''
        i = 0
        while i < len(src):
            if in_block:
                end = src.find('*/', i)
                if end == -1:
                    break
                in_block = False
                i = end + 2
                continue
            opens = src.find('/*', i)
            slash = src.find('//', i)
            while slash > 0 and src[slash - 1] == ':':
                slash = src.find('//', slash + 2)
            if opens != -1 and (slash == -1 or opens < slash):
                kept += src[i:opens]
                in_block = True
                i = opens + 2
            elif slash != -1:
                kept += src[i:slash]
                break
            else:
                kept += src[i:]
                break
        out.append(kept)
    return out


def scan(abs_path):
    """Return [(line_no, size, source)] for off-scale CHROME sizes in one file."""
    with open(abs_path, encoding='utf-8') as fh:
        lines = fh.read().split('\n')
    hits = []
    for num, (raw, code) in enumerate(zip(lines, strip_comments(lines)), 1):
        if ALLOW_MARKER in raw:
            continue
        for match in SIZE_RE.finditer(code):
            size = int(match.group(1))
            if size >= ILLUSTRATION_MIN or size in ON_SCALE:
                continue
            hits.append((num, size, raw.strip()[:104]))
    return hits


def normalise(root, spelling):
    """Any spelling of a path -> `src/...` relative to <root>/frontend."""
    path = spelling
    if os.path.isabs(path):
        path = os.path.relpath(path, root)
    for prefix in ('frontend/', './'):
        if path.startswith(prefix):
            path = path[len(prefix):]
    return path


def load_baseline(path):
    counts = {}
    if not os.path.exists(path):
        return counts
    with open(path, encoding='utf-8') as fh:
        for line in fh:
            line = line.strip()
            if not line or line.startswith('#'):
                continue
            count, _, rel = line.partition(' ')
            counts[rel.strip()] = int(count)
    return counts


def all_frontend_files(root):
    base = os.path.join(root, 'frontend', 'src')
    for dirpath, dirnames, filenames in os.walk(base):
        dirnames[:] = [d for d in dirnames if d != 'node_modules']
        for name in sorted(filenames):
            if name.endswith(('.js', '.jsx')):
                full = os.path.join(dirpath, name)
                yield os.path.relpath(full, os.path.join(root, 'frontend'))


def regen(root, baseline_path):
    rows = []
    illegible = 0
    for rel in sorted(all_frontend_files(root)):
        hits = scan(os.path.join(root, 'frontend', rel))
        if hits:
            rows.append((len(hits), rel))
            illegible += sum(1 for _, size, _ in hits if size < LEGIBLE_MIN)
    total = sum(n for n, _ in rows)
    with open(baseline_path, 'w', encoding='utf-8') as fh:
        fh.write('# Off-scale CHROME icon sizes still present per file (T956).\n')
        fh.write('# On the scale: 16 topbar / 14 toolbar / 12 inline marker.\n')
        fh.write('# Sizes >= %d are illustrations and are NOT counted here.\n'
                 % ILLUSTRATION_MIN)
        fh.write('# Format: <count> <path relative to frontend/>\n')
        fh.write('# This is DEBT, not permission. edablo-lint fails a file that\n')
        fh.write('# exceeds its number; a file that drops below it should be\n')
        fh.write('# locked in here (check_icon_sizes.py --regen).\n')
        fh.write('# Of the %d below, %d are under %d px -- an icon carrying\n'
                 % (total, illegible, LEGIBLE_MIN))
        fh.write('# meaning (AlertTriangle, Lock, Link2Off) that nobody can read.\n')
        fh.write('# Those are the ones worth burning down first.\n')
        for count, rel in sorted(rows, key=lambda r: (-r[0], r[1])):
            fh.write('%d %s\n' % (count, rel))
    print('check_icon_sizes: baseline rebuilt -- %d off-scale size(s) in %d '
          'file(s), %d of them under %d px'
          % (total, len(rows), illegible, LEGIBLE_MIN))
    return 0


def main():
    ap = argparse.ArgumentParser(add_help=True)
    ap.add_argument('--root', default=None)
    ap.add_argument('--regen', action='store_true')
    ap.add_argument('files', nargs='*')
    args = ap.parse_args()

    root = args.root
    if not root:
        try:
            root = subprocess.check_output(
                ['git', 'rev-parse', '--show-toplevel'],
                stderr=subprocess.DEVNULL).decode().strip()
        except Exception:
            print('check_icon_sizes: cannot resolve repo root', file=sys.stderr)
            return 2
    baseline_path = os.path.join(root, 'backend', 'scripts', BASELINE_NAME)

    if args.regen:
        return regen(root, baseline_path)

    # T1597: an empty file list used to mean "checked nothing" AND "found
    # nothing", and both exited 0. Exit 2 says NO DATA, which is neither a pass
    # nor a violation. edablo-lint always passes files, so the wired-up path is
    # unchanged; what changes is that a hand-run `--root .` can no longer look
    # like a clean tree.
    if not args.files:
        print('check_icon_sizes: no files given -- nothing checked '
              '(pass files, or --regen to rebuild the baseline)', file=sys.stderr)
        return 2

    baseline = load_baseline(baseline_path)
    failures = []
    improved = []

    # T1597: a gate is green exactly as far as it LOOKED, and until now it never
    # said how far that was. `scanned` counts the files actually read; `skipped`
    # counts paths that were handed over but are not frontend sources or do not
    # exist -- the difference between "22 files, clean" and "your paths were
    # wrong" was invisible, and both printed nothing.
    scanned = skipped = 0
    for spelling in args.files:
        rel = normalise(root, spelling)
        if not rel.endswith(('.js', '.jsx')):
            skipped += 1
            continue
        abs_path = os.path.join(root, 'frontend', rel)
        if not os.path.isfile(abs_path):
            skipped += 1
            continue
        scanned += 1
        hits = scan(abs_path)
        allowed = baseline.get(rel, 0)
        if len(hits) > allowed:
            failures.append((rel, allowed, hits))
        elif len(hits) < allowed:
            improved.append((rel, allowed, len(hits)))

    for rel, allowed, now in improved:
        print('check_icon_sizes: %s is down to %d off-scale size(s) (baseline '
              '%d) -- lock it in with --regen' % (rel, now, allowed))

    if not failures:
        # T1597: `scanned == 0` here is NOT an error, and that is a deliberate
        # limit of what this gate can know. edablo-lint hands every gate the
        # SAME file list, unfiltered, so a backend-only commit legitimately
        # arrives with no .js/.jsx in it -- refusing would fail the lint for
        # touching a Python file. What it must not do is look identical to a
        # clean run of 300 files, which is KL-682 exactly. So it says which
        # of the two happened, the way check_dead_imports already does for
        # the mirror case.
        if not scanned:
            print('check_icon_sizes: no frontend .js/.jsx in this set -- nothing checked '
                  '(%d path(s) skipped)' % skipped)
            return 0
        print('check_icon_sizes: OK (%d file(s) checked%s, %d baselined)'
              % (scanned, ', %d skipped' % skipped if skipped else '',
                 len(baseline)))
        return 0

    print('')
    print('check_icon_sizes: off-scale chrome icon size added (T956)')
    for rel, allowed, hits in failures:
        print('  %s -- %d off-scale size(s), baseline %d'
              % (rel, len(hits), allowed))
        for num, size, source in hits:
            note = 'ILLEGIBLE -- under %d px' % LEGIBLE_MIN if size < LEGIBLE_MIN else ''
            print('      L%-5d size={%-2d} %-22s %s' % (num, size, note, source))
    print('')
    print('  The chrome scale (role, not taste):')
    for value, role in ROLES:
        print('      %-6s %s' % (value, role))
    print('')
    print('  13 and 15 are gone because they are indistinguishable from 14, and')
    print('  a value nobody can tell apart is a value nobody can copy correctly.')
    print('  ONE EXCEPTION THIS GATE CANNOT SEE: an icon paired with a text')
    print('  LABEL takes its size from the label, not from the band -- 13 next')
    print('  to text-[11px] is right, and 16 there would be the regression.')
    print('  If that is your case, put %s in a comment' % ALLOW_MARKER)
    print('  on that line. Do not raise the baseline by hand.')
    return 1


if __name__ == '__main__':
    sys.exit(main())
