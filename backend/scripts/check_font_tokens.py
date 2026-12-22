#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Ratchet gate for lettering (font sizes) in the frontend (T971).

The scale after T971 S1/S2: the interface speaks THREE sizes -- text-sm
(content), text-xs (the default voice), text-2xs = ['11px','15px'] (meta:
descriptions, timestamps, eyebrows, labels). Any NAMED Tailwind size class is
on the scale by definition; this gate never has to list them, because it only
flags the two off-scale spellings:

  1. arbitrary LENGTH classes  -- text-[11px], text-[10px], text-[1.2em]...
     Unlike the radius/shadow gates, the arbitrary form here is NOT an
     opt-out: it IS the historical debt spelling (480 uses before S1). The
     opt-out is the marker, nothing else.
  2. inline numeric fontSize    -- fontSize: 12, fontSize: '11px',
     fontSize: 12.5. A dynamic value (fontSize: sz.font) is not a literal
     and is not counted.

Below-legible labelling: a literal under 11px is tagged so the report reads
as a burn-down list ordered by harm -- the same LEGIBLE_MIN idea as the icon
gate. The known swap loophole is accepted there and accepted here: the
per-file count cannot tell one 12px debt traded for one 9px; review does.

PATH exclusION, on purpose and narrow: fontSize keys under src/widgets/Chart/
and src/widgets/CadViewer/ are chart/canvas OPTIONS, not CSS -- no class can
reach them, so counting them would manufacture unburnable debt. The class
spelling is still checked there; only the inline check skips those trees.

Escape hatch: `edablo-lint-allow-font` in a comment ON THE LINE. Half-size
candidates (FormulaEditor's 12.5 monospace metrics) stay countable debt until
S3 rules on them -- if the ruling is "deliberate optical size", the marker is
how it is recorded.

Usage (normally invoked by edablo-lint):
    check_font_tokens.py --root <repo-root> src/components/Foo.jsx ...
    check_font_tokens.py --root <repo-root> --regen

Exit: 0 = within baseline, 1 = over it.
"""

import argparse
import os
import re
import subprocess
import sys

BASELINE_NAME = 'font_tokens_baseline.txt'
ALLOW_MARKER = 'edablo-lint-allow-font'
LEGIBLE_MIN_PX = 11.0

CLASS_RE = re.compile(r'\btext-\[(\d+(?:\.\d+)?)(px|rem|em)\]')
INLINE_RE = re.compile(r'fontSize:\s*[\'"]?(\d+(?:\.\d+)?)(px)?[\'"]?')
INLINE_EXCLUDE = ('src/widgets/Chart/', 'src/widgets/CadViewer/')


def strip_comments(lines):
    """Blank // and /* */ comments, preserving line numbering. Same naive
    approach as the sibling gates: a // inside a string ends that line early,
    which can hide a size but never invent one."""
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


def classify(value_px_or_none, unit):
    if unit == 'px' and value_px_or_none is not None and value_px_or_none < LEGIBLE_MIN_PX:
        return 'below-legible (<11px)'
    return 'arbitrary size'


def scan(abs_path, rel):
    with open(abs_path, encoding='utf-8') as fh:
        lines = fh.read().split('\n')
    inline_ok = not any(rel.replace('\\', '/').startswith(p) for p in INLINE_EXCLUDE)
    hits = []
    for num, (raw, code) in enumerate(zip(lines, strip_comments(lines)), 1):
        if ALLOW_MARKER in raw:
            continue
        for match in CLASS_RE.finditer(code):
            value = float(match.group(1))
            hits.append((num, classify(value, match.group(2)), raw.strip()[:104]))
        if inline_ok:
            for match in INLINE_RE.finditer(code):
                value = float(match.group(1))
                unit = 'px'  # numeric literals in style objects are px
                hits.append((num, classify(value, unit), raw.strip()[:104]))
    return hits


def normalise(root, spelling):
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
    below = 0
    for rel in sorted(all_frontend_files(root)):
        hits = scan(os.path.join(root, 'frontend', rel), rel)
        if hits:
            rows.append((len(hits), rel))
            below += sum(1 for _, label, _ in hits if label.startswith('below'))
    total = sum(n for n, _ in rows)
    with open(baseline_path, 'w', encoding='utf-8') as fh:
        fh.write('# Off-scale lettering still present per file (T971).\n')
        fh.write('# The scale: named Tailwind sizes incl. text-2xs (11/15).\n')
        fh.write('# Counted here: arbitrary text-[N px|rem|em] classes and inline\n')
        fh.write('# numeric fontSize literals. NOT counted: fontSize keys under\n')
        fh.write('# src/widgets/Chart/ and src/widgets/CadViewer/ (chart/canvas\n')
        fh.write('# options, not CSS). Literals under 11px are the below-legible\n')
        fh.write('# burn-down head. Format: <count> <path relative to frontend/>.\n')
        fh.write('# Debt, not permission; lock progress in with --regen.\n')
        for count, rel in sorted(rows, key=lambda r: (-r[0], r[1])):
            fh.write('%d %s\n' % (count, rel))
    print('check_font_tokens: baseline rebuilt -- %d off-scale size(s) in %d '
          'file(s), %d below-legible' % (total, len(rows), below))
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
            print('check_font_tokens: cannot resolve repo root', file=sys.stderr)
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
        print('check_font_tokens: no files given -- nothing checked '
              '(pass files, or --regen to rebuild the baseline)', file=sys.stderr)
        return 2

    baseline = load_baseline(baseline_path)
    failures, improved = [], []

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
        hits = scan(abs_path, rel)
        allowed = baseline.get(rel, 0)
        if len(hits) > allowed:
            failures.append((rel, allowed, hits))
        elif len(hits) < allowed:
            improved.append((rel, allowed, len(hits)))

    for rel, allowed, now in improved:
        print('check_font_tokens: %s is down to %d off-scale size(s) '
              '(baseline %d) -- lock it in with --regen' % (rel, now, allowed))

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
            print('check_font_tokens: no frontend .js/.jsx in this set -- nothing checked '
                  '(%d path(s) skipped)' % skipped)
            return 0
        print('check_font_tokens: OK (%d file(s) checked%s, %d baselined)'
              % (scanned, ', %d skipped' % skipped if skipped else '',
                 len(baseline)))
        return 0

    print('')
    print('check_font_tokens: off-scale lettering added (T971)')
    for rel, allowed, hits in failures:
        print('  %s -- %d off-scale size(s), baseline %d'
              % (rel, len(hits), allowed))
        for num, label, source in hits:
            print('      L%-5d %-22s %s' % (num, label, source))
    print('')
    print('  The interface speaks three sizes: text-sm (content), text-xs')
    print('  (default), text-2xs (meta, 11/15). Use the named classes; an')
    print('  arbitrary text-[Npx] or an inline numeric fontSize is debt, and')
    print('  anything under 11px is the below-legible burn-down head.')
    print('')
    print('  If a raw value is genuinely required, put %s' % ALLOW_MARKER)
    print('  in a comment on that line. Do not raise the baseline by hand.')
    return 1


if __name__ == '__main__':
    sys.exit(main())
