#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T1090 S3 -- user-visible labels may only be ordered through the shared collation.

Sorting labels with a bare compare puts every Latin letter that has NO NFKD
decomposition after Z: L-with-stroke (U+0141), O-with-stroke, the AE/OE
ligatures, thorn, eth. On a chart axis of Polish surnames "Lukasik" lands
below "Zawadzka" while every a/o/z + combining mark sorts correctly, which is
why the bug reads as random rather than as broken collation.

The app already owned one answer per side before this gate existed:

    backend/collation.py               sort_key()        -- server-ordered labels
    frontend/src/utils/sortingFns.js   collatorCompare() -- client-ordered labels

and the bug still shipped three times (table, pivot, chart), because nothing
connected a NEW sort site to either of them. Writing the shared function was
never the hard part; reaching for it is. This script is that connection.

What it rejects:
  * .localeCompare() anywhere in frontend/src except sortingFns.js -- every
    such call is a hand-rolled copy of the shared collator, and the next one
    will be written by someone who does not know the shared one exists.
  * a Python sort key that folds case with .lower(): case folding is not a
    collation, it leaves U+0141 exactly where it was.
  * a bare sorted(x) / x.sort() over a list whose name says it holds labels.

Escape hatch, on the offending line:  # noqa: collation   /   // noqa: collation
Use it when the values are identifiers, e-mail addresses or file stems -- data
nobody reads as an alphabet. Page ids and owner e-mails are the existing cases.

Pure text scan: no imports from the app, no DB, no node_modules, so it runs as
a pre-eslint gate exactly like check_palette_sync and check_groupable_sync.

    python3 backend/scripts/check_collation.py     # exit 1 on a violation
"""
import re
import sys
from pathlib import Path

import gate_root   # T1561
ROOT = Path(gate_root.root_from_argv(Path(__file__).resolve().parents[2]))
FE = ROOT / 'frontend' / 'src'
BE = ROOT / 'backend'

SORTING_FNS = FE / 'utils' / 'sortingFns.js'
COLLATION = BE / 'collation.py'

_NOQA = re.compile(r'noqa:\s*collation')

# Frontend: any localeCompare outside the one module that owns the collator.
_JS_LOCALE = re.compile(r'\.localeCompare\s*\(')

# Backend: list names that carry labels rather than ids. Kept deliberately
# short -- a name that has to be argued about belongs in the noqa lane, not
# in this tuple.
_LABEL_VARS = ('cats', 'cat_seen', 'categories', 'labels', 'glabels',
               'series', 'ser_seen', 'names', 'titles', 'groups', 'group_keys')

_PY_LOWER_KEY = re.compile(
    r'key\s*=\s*(?:str\.lower\b|lambda[^:]*:\s*[^,)]*\.lower\(\s*\))')
_PY_BARE_SORTED = re.compile(r'\bsorted\(\s*(?:' + '|'.join(_LABEL_VARS) + r')\s*\)')
_PY_BARE_SORT = re.compile(r'\b(?:' + '|'.join(_LABEL_VARS) + r')\.sort\(\s*\)')

# T1101: a collation key computed without a locale silently means DEFAULT_LOCALE,
# which is one specific alphabet imposed on every reader. Two shapes to catch:
# a one-argument call, and the function passed as a bare key= reference (which
# can only ever be called with one argument).
_PY_KEY_NO_LOCALE = re.compile(r'\b(?:sort_key|_label_key)\(\s*[^,()]*\)')
_PY_KEY_AS_REF = re.compile(r'key\s*=\s*(?:sort_key|_label_key)\s*[,)]')

_JS_HINT = ("import { collatorCompare } from '.../utils/sortingFns' "
            "(one shared Intl.Collator)")
_PY_HINT = ("from .collation import sort_key as _label_key "
            "(the server-side twin of that collator)")


def _scan(path, suffixes):
    for p in sorted(path.rglob('*')):
        if p.is_file() and p.suffix in suffixes:
            yield p


def _lines(p):
    text = p.read_text(encoding='utf-8', errors='replace')
    return enumerate(text.splitlines(), 1)


def main():
    problems = []

    if FE.is_dir():
        for p in _scan(FE, {'.js', '.jsx'}):
            if p == SORTING_FNS:
                continue
            for n, line in _lines(p):
                if _NOQA.search(line):
                    continue
                if _JS_LOCALE.search(line):
                    problems.append((p, n, 'localeCompare() outside sortingFns.js', _JS_HINT))

    if BE.is_dir():
        for p in _scan(BE, {'.py'}):
            if p == COLLATION or 'scripts' in p.relative_to(ROOT).parts:
                continue
            for n, line in _lines(p):
                if _NOQA.search(line):
                    continue
                if _PY_LOWER_KEY.search(line):
                    problems.append((p, n, '.lower() as a sort key is case folding, not collation', _PY_HINT))
                elif _PY_KEY_NO_LOCALE.search(line) or _PY_KEY_AS_REF.search(line):
                    problems.append((p, n, 'collation key built without a locale -- silently picks one alphabet for every reader',
                                     'pass the request locale: sort_key(value, loc), where loc comes from '
                                     'collation.locale_from_headers(request.headers.get("x-collation-locale"), '
                                     'request.headers.get("accept-language"))'))
                elif _PY_BARE_SORTED.search(line) or _PY_BARE_SORT.search(line):
                    problems.append((p, n, 'label list sorted with no collation key', _PY_HINT))

    # T1669: this gate's verdict was the one case in the family INDISTINGUISHABLE from
    # its own success -- on a root with neither frontend/src nor backend it printed
    # 'OK (labels ordered through the shared collation)', character for character the
    # same sentence as a real pass, differing only in the tree tag. Nothing in the line
    # says whether a single file was opened.
    if not FE.is_dir() and not BE.is_dir():
        return gate_root.nothing_to_check(
            'check_collation', ROOT, 'neither frontend/src nor backend',
            'Pass --root <repo>. The success line of this gate carries no count,',
            'so an empty scan would be unreadable from the verdict alone.')

    if not problems:
        print('check_collation: OK (labels ordered through the shared collation)' + gate_root.tag(ROOT))
        return 0

    print('check_collation: labels must be ordered through the shared collation.')
    print('  A bare compare sorts L-with-stroke, O-with-stroke, AE/OE, thorn and')
    print('  eth after Z, so an alphabetical list looks broken in half of Europe.')
    for p, n, what, hint in problems:
        print(f'  {p.relative_to(ROOT)}:{n}: {what}')
        print(f'      -> {hint}, or mark the line # noqa: collation if these are ids')
    return 1


if __name__ == '__main__':
    sys.exit(main())
