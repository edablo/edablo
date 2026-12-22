#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Gate for select metrics (T968 S4): on a <select>, a STRING-LITERAL
className carrying metric utilities means the metrics live outside the map.

After T968 S1-S3 every admin select takes its metrics (height, text size,
horizontal padding) from components/fieldDensity -- either through
selectCls()/inputCls(), a template composed from DENSITY, or the <Select>
component. All of those are EXPRESSIONS in JSX. The one spelling that cannot
be map-derived is a plain string literal:

    <select className="text-sm px-2 py-1 ..." />     <- off the map
    <select className={selectCls('inline')} />        <- the map
    <select className={`${DENSITY.form.box} ...`} />  <- the map, composed
    <select {...common} />                            <- runtime form surface

So the invariant is textual and честная: a string-literal className on a
<select> that contains a METRIC utility (h-*, px-*, py-*, text-<size>,
min-h-*) is counted. Literals without metrics ("appearance-none") pass --
cosmetics are not density. Expression classNames pass by construction, which
is exactly why the two runtime exceptions named in the S3 commit
(PublicFormBody's spread, FieldDisplay's composed inputCls) need no markers.

At the freeze this baseline should be EMPTY or nearly so; per INSTRUKCJA's
"clean means finished" norm the gate lands after the migration, not instead
of it. Escape hatch for a genuine one-off: `edablo-lint-allow-select` in a
comment on the tag's first line.

Usage (normally via edablo-lint):
    check_select_metrics.py --root <repo-root> src/components/Foo.jsx ...
    check_select_metrics.py --root <repo-root> --regen
Exit: 0 = within baseline, 1 = over it.
"""

import argparse
import os
import re
import subprocess
import sys

BASELINE_NAME = 'select_metrics_baseline.txt'
ALLOW_MARKER = 'edablo-lint-allow-select'
TAG_WINDOW = 8  # a <select ...> tag rarely spans more lines before '>'

METRIC_RE = re.compile(
    r'\b(?:h-\d|min-h-|px-\d|px-\[|py-\d|py-\[|text-(?:2xs|xs|sm|base|lg|xl|\[))')
LITERAL_CLASS_RE = re.compile(r'className\s*=\s*(["\'])(.*?)\1', re.S)
EXPR_CLASS_RE = re.compile(r'className\s*=\s*\{')


def strip_comments(text):
    """Blank // and /* */ comments (same naive family approach); string-aware
    enough for gate purposes -- a false hide is possible, a false hit is not."""
    out = []
    in_block = False
    for src in text.split('\n'):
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
    with open(abs_path, encoding='utf-8') as fh:
        raw_lines = fh.read().split('\n')
    code_lines = strip_comments(raw_lines and '\n'.join(raw_lines) or '')
    hits = []
    for idx, code in enumerate(code_lines):
        pos = 0
        while True:
            pos = code.find('<select', pos)
            if pos == -1:
                break
            col = pos
            pos += 1
            if ALLOW_MARKER in raw_lines[idx]:
                continue
            # The window starts AT the tag, not at the line start -- otherwise
            # an earlier element's literal className on the same line would be
            # read as this select's.
            window = '\n'.join([code[col:]] + code_lines[idx + 1:idx + TAG_WINDOW])
            end = window.find('>')
            tag = window[:end if end != -1 else len(window)]
            m = LITERAL_CLASS_RE.search(tag)
            if not m:
                continue  # expression className or none -> map-derived / n/a
            if METRIC_RE.search(m.group(2)):
                hits.append((idx + 1, m.group(2).strip()[:96]))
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
    for rel in sorted(all_frontend_files(root)):
        hits = scan(os.path.join(root, 'frontend', rel))
        if hits:
            rows.append((len(hits), rel))
    total = sum(n for n, _ in rows)
    with open(baseline_path, 'w', encoding='utf-8') as fh:
        fh.write('# <select> tags whose className is a STRING LITERAL with metric\n')
        fh.write('# utilities (T968) -- metrics living outside the density map.\n')
        fh.write('# Expressions (selectCls, DENSITY templates, <Select>) pass by\n')
        fh.write('# construction. Expected empty; anything here is a regression\n')
        fh.write('# or a case for the edablo-lint-allow-select marker.\n')
        fh.write('# Format: <count> <path relative to frontend/>.\n')
        for count, rel in sorted(rows, key=lambda r: (-r[0], r[1])):
            fh.write('%d %s\n' % (count, rel))
    print('check_select_metrics: baseline rebuilt -- %d literal-metric '
          'select(s) in %d file(s)' % (total, len(rows)))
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
            print('check_select_metrics: cannot resolve repo root', file=sys.stderr)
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
        print('check_select_metrics: no files given -- nothing checked '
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
        hits = scan(abs_path)
        allowed = baseline.get(rel, 0)
        if len(hits) > allowed:
            failures.append((rel, allowed, hits))
        elif len(hits) < allowed:
            improved.append((rel, allowed, len(hits)))

    for rel, allowed, now in improved:
        print('check_select_metrics: %s is down to %d (baseline %d) -- lock '
              'it in with --regen' % (rel, now, allowed))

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
            print('check_select_metrics: no frontend .js/.jsx in this set -- nothing checked '
                  '(%d path(s) skipped)' % skipped)
            return 0
        print('check_select_metrics: OK (%d file(s) checked%s, %d baselined)'
              % (scanned, ', %d skipped' % skipped if skipped else '',
                 len(baseline)))
        return 0

    print('')
    print('check_select_metrics: a select left the density map (T968)')
    for rel, allowed, hits in failures:
        print('  %s -- %d literal-metric select(s), baseline %d'
              % (rel, len(hits), allowed))
        for num, cls in hits:
            print('      L%-5d className="%s"' % (num, cls))
    print('')
    print("  Select metrics live in components/fieldDensity: selectCls('inline')")
    print("  is the 28px row control, selectCls('form') the 36px panel field,")
    print('  and a template from DENSITY composes the exotic cases (brand')
    print('  focus, conditional borders, borderless ghosts). A string literal')
    print('  with h-/px-/py-/text- on a <select> bypasses the one source.')
    print('')
    print('  Genuine one-off? Put %s in a comment' % ALLOW_MARKER)
    print('  on the tag line. Do not raise the baseline by hand.')
    return 1


if __name__ == '__main__':
    sys.exit(main())
