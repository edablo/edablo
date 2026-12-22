#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Ratchet against raw localStorage / sessionStorage access in the frontend (T1177).

`utils/storage.js` has been the single entrance to web storage since T461, and
the rule "migrate when you touch it" has been policy ever since. The policy was
MEASURED and it does not hold -- the trend reversed and went up:

    2026-07-23  46 raw lines in 14 files
    2026-08-26  79 raw lines in 24 files   (audit)
    2026-08-27  79 raw lines in 24 files   (independent recount)

That is why this is a gate and not another paragraph. A raw `localStorage.getItem`
THROWS in a private window, in a browser blocking site data, and during thumbnail
capture; each raw site is a place the page can die for one user in a way nobody
can reproduce here. The helper swallows exactly that.

TWO CORRECTIONS to the audit's number, both found while building this and both
the reason the baseline is not simply frozen at 79 (T1177):

  * 7 of the 79 hits are COMMENTS -- prose mentioning the word, not access.
    `hooks/useWidgetViews.js` is in the audit's list of ten NEW offenders on the
    strength of a single such line; it touches storage nowhere.
  * 47 of the remaining hits reach for sessionStorage, which utils/storage.js
    did not wrap at all until this ticket. Those sites were not ignoring the
    rule -- there was no rule they could follow. The helper grew the missing
    half in the same commit, so this baseline counts debt that can be paid.

Deliberately NOT implemented: an exemption for `state/*` singletons (variant B
on the ticket). It was proposed because such a module owns its key and plays the
helper's role -- true, but the reason it had to keep raw access was the missing
sessionStorage half. With that gone the exemption buys nothing and costs a fuzzy
boundary ("what counts as a singleton") in an otherwise mechanical gate. The maintainer's
call to reinstate; nothing here depends on it.

Usage (normally invoked by edablo-lint, not by hand):
    check_storage_access.py --root <repo-root> src/components/Foo.jsx ...
    check_storage_access.py --root <repo-root> --regen      # rebuild baseline

Exit: 0 = no file exceeds its baseline, 1 = at least one does.
"""

import argparse
import os
import re
import sys

BASELINE_NAME = 'storage_access_baseline.txt'
ALLOW_MARKER = 'edablo-lint-allow-storage'
# The helper itself is the one place raw access belongs.
HELPER = 'src/utils/storage.js'

ACCESS_RE = re.compile(r'\b(?:local|session)Storage\s*\.')
COMMENT_RE = re.compile(r'^\s*(?://|\*|/\*)')

REPLACEMENTS = """  localStorage.getItem(k)        -> readRaw(k) / readJSON(k, fallback)
  localStorage.setItem(k, v)     -> writeRaw(k, v) / writeJSON(k, v)
  localStorage.removeItem(k)     -> removeKey(k)
  sessionStorage.getItem(k)      -> readSessionRaw(k) / readSessionJSON(k, fallback)
  sessionStorage.setItem(k, v)   -> writeSessionRaw(k, v) / writeSessionJSON(k, v)
  sessionStorage.removeItem(k)   -> removeSessionKey(k)
  all from frontend/src/utils/storage.js -- they never throw."""


def scan(abs_path):
    """Line numbers with raw storage access, comments and opt-outs excluded."""
    hits = []
    try:
        with open(abs_path, encoding='utf-8') as fh:
            lines = fh.read().split('\n')
    except (OSError, UnicodeDecodeError):
        return hits
    for i, raw in enumerate(lines, 1):
        if ALLOW_MARKER in raw or COMMENT_RE.match(raw):
            continue
        if ACCESS_RE.search(raw):
            hits.append((i, raw.strip()[:100]))
    return hits


def resolve(root, path):
    """Absolute path for an argument, whatever directory edablo-lint calls from.

    edablo-lint does `cd frontend` before invoking the ratchets and passes paths
    relative to THAT (`src/utils/jumpTab.js`), while a human runs this from the
    repo root and types `frontend/src/utils/jumpTab.js`. Resolving only against
    --root made every edablo-lint argument miss os.path.isfile and get skipped,
    so the gate reported OK on a file it had never opened -- the T1091 shape,
    where a green gate is not evidence the path ran. Try CWD first, then root.
    """
    if os.path.isabs(path):
        return path
    here = os.path.abspath(path)
    if os.path.isfile(here):
        return here
    return os.path.abspath(os.path.join(root, path))


def normalise(root, path):
    """Path relative to frontend/, the spelling the baseline uses."""
    ap = resolve(root, path)
    fe = os.path.join(os.path.abspath(root), 'frontend') + os.sep
    return ap[len(fe):].replace(os.sep, '/') if ap.startswith(fe) else None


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


def all_frontend_files(root):
    base = os.path.join(root, 'frontend', 'src')
    for dirpath, _dirs, names in os.walk(base):
        for n in names:
            if n.endswith('.js') or n.endswith('.jsx'):
                yield os.path.join(dirpath, n)


def regen(root, baseline_path):
    counts = {}
    for ap in all_frontend_files(root):
        rel = normalise(root, ap)
        if rel is None or rel == HELPER:
            continue
        hits = scan(ap)
        if hits:
            counts[rel] = len(hits)
    with open(baseline_path, 'w', encoding='utf-8') as fh:
        fh.write('# Raw localStorage / sessionStorage access still present per file\n')
        fh.write('# (T1177). Format: <count> <path relative to frontend/>\n')
        fh.write('# This is DEBT, not permission. edablo-lint fails a file that\n')
        fh.write('# exceeds its number; a file that drops below it should be\n')
        fh.write('# locked in here (check_storage_access.py --regen).\n')
        fh.write('# Raising a number by hand to push a commit through is not a\n')
        fh.write('# fix, it is walking around the gate.\n')
        fh.write('# Comments mentioning storage are not counted; a justified raw\n')
        fh.write('# site takes the marker `%s` on its line.\n' % ALLOW_MARKER)
        fh.write('# The helper itself (%s) is exempt by definition.\n' % HELPER)
        for rel in sorted(counts):
            fh.write('%d %s\n' % (counts[rel], rel))
    print('check_storage_access: baseline rebuilt -- %d raw site(s) in %d file(s)'
          % (sum(counts.values()), len(counts)))
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', required=True)
    ap.add_argument('--regen', action='store_true')
    ap.add_argument('files', nargs='*')
    args = ap.parse_args()

    root = os.path.abspath(args.root)
    baseline_path = os.path.join(root, 'backend', 'scripts', BASELINE_NAME)
    if args.regen:
        return regen(root, baseline_path)

    # T1661: with no files this reported SUCCESS for zero work, which is
    # indistinguishable from "checked, clean" to every caller that reads an exit
    # code -- and this gate is a candidate for CI, where that would have become a
    # GREEN step that checked nothing. Exit 2 says NO DATA, which is neither pass
    # nor fail. Same fix, same wording as check_color_tokens (T1490); it was made
    # there once and never propagated, which is why three gates answered the same
    # question three different ways. edablo-lint exits before calling any gate
    # when its file list is empty, so the wired-up path is unchanged.
    if not args.files:
        print('check_storage_access: no files given -- nothing checked '
              '(pass files, or --regen to rebuild the baseline)', file=sys.stderr)
        return 2

    baseline = load_baseline(baseline_path)
    bad, improved = [], []
    for f in args.files:
        rel = normalise(root, f)
        if rel is None or rel == HELPER:
            continue
        ap_ = resolve(root, f)
        if not os.path.isfile(ap_):
            continue
        hits = scan(ap_)
        allowed = baseline.get(rel, 0)
        if len(hits) > allowed:
            bad.append((rel, hits, allowed))
        elif len(hits) < allowed:
            improved.append((rel, len(hits), allowed))

    for rel, hits, allowed in bad:
        print('check_storage_access: %s -- %d raw storage site(s), baseline %d'
              % (rel, len(hits), allowed))
        for ln, text in hits:
            print('    %s:%d: %s' % (rel, ln, text))
    if bad:
        print('\nUse the helper instead of the raw object:')
        print(REPLACEMENTS)
        print('\nA raw site that is genuinely right takes `%s` on its line.'
              % ALLOW_MARKER)
        return 1

    for rel, now, allowed in improved:
        print('check_storage_access: %s is down to %d (baseline %d) -- lock it in '
              'with check_storage_access.py --regen' % (rel, now, allowed))
    if args.files:
        print('OK (%d raw storage site(s) baselined across the tree)'
              % sum(baseline.values()))
    return 0


if __name__ == '__main__':
    sys.exit(main())
