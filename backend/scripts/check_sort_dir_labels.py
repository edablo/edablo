#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T1093 S4 -- guard against a seventh copy of the sort-direction vocabulary.

frontend/src/utils/sortDirLabels.js is the single source of truth for what a
sort direction is CALLED. Before T1093 the same rule existed in four places
(GroupingRow, GroupSortTabs, GroupPanel, SortPanel) and had already drifted --
two copies had lost Rollup and FormulaDate, so one panel labelled a rollup
column "A-Z" while the identical control one tab over said "1->9". Two further
panels (PivotDisplayCfg, ChartSortCfg) never consulted the vocabulary at all and
shipped hardcoded "Newest first" / "Ascending" onto axes that were usually text.

Documenting that trap a second time would not have stopped a seventh copy, so
this script makes one impossible: a direction label literal outside the module
fails the lint.

WHAT COUNTS AS A COPY. The unambiguous markers are the numeric and chronological
pairs -- '9->1', '1->9', 'latest->earliest', 'earliest->latest' -- plus the
retired 'Newest first' / 'Oldest first'. Nothing but a direction toggle ever
spells those.

'A-Z' and 'Z-A' are deliberately NOT flagged on their own: they are also the
label of an ACTION ("Sort A-Z" in the column menu and the raw-data sidebar),
which is a different thing from naming a direction, and flagging those would
teach people to ignore this gate. They are only reported in a file that already
trips one of the unambiguous markers -- i.e. a file that is demonstrably
rebuilding the vocabulary.

Comments are skipped: the modules that were converted explain in prose what they
used to say, and that prose is the documentation, not a violation. Block
comments are stripped properly rather than by a "line starts with //" guess --
the first version of this script flagged its own JSX comment, which is exactly
the kind of noise that gets a gate switched off.

    python3 backend/scripts/check_sort_dir_labels.py     # exit 1 on a new copy
"""
import os
import sys

import gate_root   # T1561
ROOT = gate_root.root_from_argv(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
SRC = os.path.join(ROOT, 'frontend', 'src')
CANONICAL = os.path.join('utils', 'sortDirLabels.js')

# Spellings only a direction toggle produces.
HARD = ('9\u21921', '1\u21929', 'latest\u2192earliest', 'earliest\u2192latest',
        'Newest first', 'Oldest first')
# Ambiguous with the "Sort A-Z" action; only reported alongside a HARD hit.
SOFT = ('A\u2192Z', 'Z\u2192A')


def strip_comments(text):
    """Blank out // and /* */ comments, keeping line count and column offsets.

    Not a JS parser: a '//' inside a string literal (a URL) blanks the rest of
    that line. Acceptable -- the cost is missing a label spelled on the same
    line as a URL, which no direction toggle does.
    """
    out = list(text)
    i, n = 0, len(text)
    while i < n:
        two = text[i:i + 2]
        if two == '/*':
            j = text.find('*/', i + 2)
            j = n if j == -1 else j + 2
            for k in range(i, j):
                if out[k] != '\n':
                    out[k] = ' '
            i = j
        elif two == '//':
            j = text.find('\n', i)
            j = n if j == -1 else j
            for k in range(i, j):
                out[k] = ' '
            i = j
        else:
            i += 1
    return ''.join(out)


def scan():
    hard_hits, soft_hits = [], []
    for base, dirs, files in os.walk(SRC):
        dirs[:] = [d for d in dirs if d != 'node_modules']
        for fn in files:
            if not fn.endswith(('.js', '.jsx')):
                continue
            path = os.path.join(base, fn)
            rel = os.path.relpath(path, SRC)
            if rel == CANONICAL:
                continue
            try:
                with open(path, encoding='utf-8') as fh:
                    text = fh.read()
            except (OSError, UnicodeDecodeError):
                continue
            for n, line in enumerate(strip_comments(text).splitlines(), 1):
                for tok in HARD:
                    if tok in line:
                        hard_hits.append((rel, n, tok, line.strip()[:100]))
                for tok in SOFT:
                    if tok in line:
                        soft_hits.append((rel, n, tok, line.strip()[:100]))
    return hard_hits, soft_hits


def main():
    if not os.path.isdir(SRC):
        print(f'SKIP: no frontend/src at {SRC}')
        return 0
    hard_hits, soft_hits = scan()
    if not hard_hits:
        print('check_sort_dir_labels: OK -- sort-direction labels come only from utils/sortDirLabels.js'
          + gate_root.tag(ROOT))
        return 0

    guilty = {rel for rel, _, _, _ in hard_hits}
    print('FAIL: sort-direction label literal outside '
          'frontend/src/utils/sortDirLabels.js')
    for rel, n, tok, text in hard_hits:
        print(f'  {rel}:{n}  {tok!r}  |  {text}')
    for rel, n, tok, text in soft_hits:
        if rel in guilty:
            print(f'  {rel}:{n}  {tok!r} (same file)  |  {text}')
    print('  fix: import { dirLabel, dirLabels } from utils/sortDirLabels and')
    print('       let the field type choose the wording. Adding a type? Extend')
    print('       the sets in that module -- not a copy here.')
    return 1


if __name__ == '__main__':
    sys.exit(main())
