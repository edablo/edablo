#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Refuse a new hand-written viewport margin for a screen-owning box (T1603).

WHY THIS EXISTS, and why it is a HARD rule rather than a ratchet. "How much of
the window stays visible beside the thing on top of it" is ONE product decision.
Measured 2026-09-07 it was written by hand in three values (90 / 92 / 94) across
25 files; measured again while migrating them, in THREE grammars, not the two
the ticket had counted:

    max-w-[92vw]                 class, 19 hits / 16 files
    min(560px, 92vw)             inline, 10 hits /  9 files
    maxWidth: '92vw'             inline, 15 hits / 14 files   <- not in the count

The third grammar is the reason this gate is not optional. The maintainer's decision
(2026-09-08) has four parts and the fourth is this file: "bramka, zeby nowa
kopia nie wjechala -- bez niej za miesiac znowu beda trzy". A gate covering two
of three spellings would have been exactly that -- the surviving spelling breeds
and the `Infra:`-style line teaches people it is watched when it is not.

Because the migration left ZERO occurrences, there is no baseline to carry: any
hit is new. That is the whole value. A ratchet here would only record debt that
does not exist.

WHERE THE LINE IS DRAWN. Only the 85-99vw band counts -- that band IS the
"leave a margin" decision. Deliberately NOT counted, because they are different
decisions that happen to use the same unit:
  * 100vw (12 hits) -- always inside calc(100vw - Npx), a FIXED pixel gutter
    rather than a percentage one. Different grammar, different intent.
  * 45vw / 50vw / 75vw -- a phone-width search input, and the record detail
    panel's share of the screen (T995 and friends). Neither is an overlay margin.

THE ONE EXCEPTION, and why an exception mechanism is required here rather than
merely convenient: main.jsx's boot-error overlay draws when the app FAILED to
start, so it may not depend on a token that the same failure could have taken
with it. A literal is correct there. Marker: `edablo-lint-allow-overlay: <why>`.

Comments are stripped before matching -- statefully, not line by line. Three
files EXPLAIN the old value in prose, including the token's OWN definition
comment in index.css, whose continuation lines carry the very spellings this
gate refuses. A per-line strip reported index.css as the violator; a check that
reads its own explanation as a violation is the same mistake in miniature.

Usage (invoked by edablo-lint and by CI, rarely by hand):
    check_overlay_width.py --root <repo-root> [files...]
"""
import argparse
import os
import re
import sys

TOKEN = '--overlay-max-w'
# The DEFINITION, not the name. A substring test passes on a renamed token
# (`--overlay-max-w-DISABLED`) and on every USE of it -- measured while writing
# the negative controls for this gate: deleting the shared value left the check
# green, which is the one failure it exists to catch.
TOKEN_DEF = re.compile(r'^\s*--overlay-max-w\s*:')
TOKEN_USE = re.compile(r'var\(\s*--overlay-max-w\s*[,)]')
MARKER = 'edablo-lint-allow-overlay'
# 85..99vw. Anchored so 100vw and 5vw cannot match.
HIT = re.compile(r'(?<![0-9])(?:8[5-9]|9[0-9])vw\b')
EXTS = ('.js', '.jsx', '.css')


def sources(root):
    base = os.path.join(root, 'frontend', 'src')
    for dirpath, dirnames, filenames in os.walk(base):
        dirnames[:] = [d for d in dirnames if d != 'node_modules']
        for name in sorted(filenames):
            if name.endswith(EXTS):
                yield os.path.join(dirpath, name)


def in_scope(root, path):
    """Is this path one that a full sweep would have looked at?

    The same three conditions sources() walks, asked of ONE path.
    """
    base = os.path.join(root, 'frontend', 'src')
    ab = os.path.abspath(os.path.join(root, path))
    try:
        if os.path.commonpath([ab, base]) != base:
            return False
    except ValueError:
        return False
    if ('%snode_modules%s' % (os.sep, os.sep)) in ab:
        return False
    return ab.endswith(EXTS) and os.path.isfile(ab)


def chosen(root, files):
    """Paths to read: the named ones when given, the whole sweep otherwise.

    T1664: the file list was parsed and then IGNORED -- every run walked all 700
    sources and cost 15.6 s, 90% of the eleven gates T1661 wants on the push
    path. An argument that promises narrowing and does not narrow is worse than
    no argument: the caller believes it narrowed.

    `skipped` is what the caller named and this gate does NOT judge. It is said
    out loud, because "nothing checked" must never read as "checked, clean".
    """
    if not files:
        return list(sources(root)), []
    keep, skip = [], []
    for f in files:
        (keep if in_scope(root, f) else skip).append(f)
    return [os.path.abspath(os.path.join(root, f)) for f in keep], skip


def blank_comments(text):
    """Replace comment bodies with spaces, keeping line numbers and length.

    Line-by-line stripping is NOT enough and this gate proved it on itself: the
    token's own explanation in index.css is a /* ... */ block whose CONTINUATION
    lines start with plain prose, so a per-line test saw `max-w-[92vw]` in the
    sentence describing the spelling being removed and reported the file that
    defines the shared value as the file violating it.
    """
    out = list(text)
    i, n = 0, len(text)
    state = None            # None | 'line' | 'block' | quote char
    while i < n:
        c = text[i]
        if state is None:
            if c in '"\'`':
                state = c
            elif text.startswith('//', i):
                state = 'line'
                out[i] = out[i + 1] = ' '
                i += 2
                continue
            elif text.startswith('/*', i):
                state = 'block'
                out[i] = out[i + 1] = ' '
                i += 2
                continue
        elif state == 'line':
            if c == '\n':
                state = None
            else:
                out[i] = ' '
        elif state == 'block':
            if text.startswith('*/', i):
                out[i] = out[i + 1] = ' '
                i += 2
                state = None
                continue
            if c != '\n':
                out[i] = ' '
        else:                                    # inside a string literal
            if c == '\\':
                i += 2
                continue
            if c == state:
                state = None
        i += 1
    return ''.join(out)


def hits_in(text):
    out = []
    for i, line in enumerate(blank_comments(text).splitlines(), 1):
        if MARKER in text.splitlines()[i - 1]:
            continue                      # named exception (read from the ORIGINAL)
        if TOKEN_DEF.match(line) or TOKEN_USE.search(line):
            continue                      # the definition, and honest uses of it
        if HIT.search(line):
            out.append((i, line.strip()[:100]))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', required=True)
    ap.add_argument('files', nargs='*')
    a = ap.parse_args()

    root = os.path.abspath(a.root)
    if not os.path.isdir(os.path.join(root, 'frontend', 'src')):
        print('check_overlay_width: %s/frontend/src not found (wrong --root?)' % root,
              file=sys.stderr)
        return 2

    # The token must EXIST, or "no hits" would mean the decision was deleted
    # rather than honoured -- silence for the wrong reason, again.
    css = os.path.join(root, 'frontend', 'src', 'index.css')
    try:
        if not any(TOKEN_DEF.match(l) for l in open(css, encoding='utf-8')):
            print('check_overlay_width: %s is not defined in frontend/src/index.css '
                  '-- the shared value is gone, so nothing here means what it says' % TOKEN,
                  file=sys.stderr)
            return 1
    except OSError as exc:
        print('check_overlay_width: cannot read index.css (%s)' % exc, file=sys.stderr)
        return 2

    paths, skipped = chosen(root, a.files)
    if skipped:
        print('check_overlay_width: %d named path(s) NOT judged (outside '
              'frontend/src, or not .js/.jsx/.css): %s'
              % (len(skipped), ', '.join(sorted(skipped)[:5])), file=sys.stderr)
    if a.files and not paths:
        print('check_overlay_width: none of the %d named path(s) is in scope -- '
              'NOTHING was checked (this is not a pass)' % len(a.files), file=sys.stderr)
        return 2

    bad, scanned = {}, 0
    for path in paths:
        try:
            text = open(path, encoding='utf-8').read()
        except OSError:
            continue
        scanned += 1
        found = hits_in(text)
        if found:
            bad[os.path.relpath(path, root)] = found

    if bad:
        for rel in sorted(bad):
            for lineno, snippet in bad[rel]:
                print('%s:%d  hand-written overlay margin: %s' % (rel, lineno, snippet))
        print('check_overlay_width: %d hand-written value(s) in %d file(s). '
              'Use max-w-overlay (class) or var(%s) (inline); an exception needs '
              'the marker `%s: <why>`.' % (sum(len(v) for v in bad.values()), len(bad), TOKEN, MARKER),
              file=sys.stderr)
        return 1

    print('check_overlay_width: OK (%d file(s), one shared value)' % scanned)
    return 0


if __name__ == '__main__':
    sys.exit(main())
