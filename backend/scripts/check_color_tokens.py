#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Ratchet against raw Tailwind colour literals in the frontend (T789).

Why this exists: the rule "helper text rides ink tokens, never `text-gray-*`"
has been in INSTRUKCJA.md for a long time, but nothing enforced it, so literals
were found one at a time, by eye, after a user noticed. Two symptoms, one cause:

  * dark  -- `bg-white` / `border-gray-*` have NO bridge at all, so a component
              written on literals stays a white island (T757, Calendar).
  * light -- the `text-gray-*` bridge DOES fire, but lands on the value the
              alias had BEFORE T266 stepped the soft aliases down. The control
              ends up one rung lighter than its neighbours and reads as disabled
              (T786, ViewSwitcher), at 2.6:1 instead of 4.8:1.

Two spellings of the same bug, so the gate reads both: Tailwind classes
(`bg-white`, `text-gray-*`) and chrome hexes written straight into inline styles
(`style={{ background: '#f3f4f6' }}`, T813) -- the latter were invisible here
until now, which is how the useTableData chips outlived three clean-up rounds.

A hard "zero literals" gate is not runnable: 530 of them live in 92 files. So
this is a per-file ratchet on top of a checked-in baseline, the same shape as
the ESLint baseline burndown (T125). New code cannot add a literal; legacy code
keeps working; every clean-up can be locked in by lowering the baseline.

Usage (normally invoked by edablo-lint, not by hand):
    check_color_tokens.py --root <repo-root> src/components/Foo.jsx ...
    check_color_tokens.py --root <repo-root> --regen      # rebuild baseline

Exit: 0 = no file exceeds its baseline, 1 = at least one does.
"""

import argparse
import os
import re
import subprocess
import sys

BASELINE_NAME = 'color_tokens_baseline.txt'
ALLOW_MARKER = 'edablo-lint-allow-literal'

# Only the four families with a documented canonical replacement. `text-white`
# is absent HERE because on most backgrounds it is correct -- white on the red,
# green, amber and dark-blue chrome in this repo is right and must stay.
#
# T1494: it is NOT correct on the ACCENT, and the sentence that used to stand
# here ("on bg-accent it IS the correct token and is right in both themes") was
# true only while --accent-fg was white in BOTH themes, i.e. while the token was
# effectively dead. T765 gave it a dark value in dark mode; the sentence stayed
# and outlived the rule it described, so twelve `edablo-lint-allow-literal
# (white on accent)` markers were granted against a rule that by then existed.
# That combination gets its own check below -- narrow on purpose.
#
# T1490: the semantic three join it. The exemption they had ("absent from the map
# on purpose") rested on a premise that expired: when it was written there was no
# token to point at. There is now -- `--danger` since 2026-06-02, `--warn` since
# T1112, `--success` added by T1490 -- and the literal does not switch with the
# theme, which is the whole cost: #dc2626 on the dark surface is about 3.9:1,
# where the token's dark value is about 6:1. Same shape as the `text-white`
# sentence T1494 removed: an exemption outliving the reason for it.
LITERAL_RE = re.compile(
    r'text-gray-\d{2,3}|bg-gray-\d{2,3}|border-gray-\d{2,3}|bg-white'
    # T2148 (audit S-32): the semantic half named three spellings, so bg-red-500,
    # text-red-600 and hover:text-red-400 went through in new code. The family is the
    # rule: there is one token for each hue, whatever the shade or the surface.
    r'|(?:text|bg|border)-(?:red|amber|green)-\d{3}'
)

# --- The wash behind a dialog (T1489) --------------------------------------
# One role, twenty-six spellings, twelve alphas, and no variant per theme: dark
# used the light value, so a 35% black over a near-black canvas barely separated
# the dialog from the page. `--backdrop` (index.css) is now that value, reached
# as `bg-backdrop` or `var(--backdrop)`.
#
# The pattern below is deliberately about the VALUE, not about the role, because
# a regex cannot tell a dialog scrim from a hand-written box-shadow -- and both
# ARE debt of the same family (the shadows have had tokens since T964). What
# separates them is the baseline: the scrims were migrated in T1489, what remains
# counted here is hand-written shadow and in-canvas veils, locked in at today's
# number so it can only shrink. A new `bg-black/40` in a new modal now fails.
# ...and the pattern must not fire on the place a value is DEFINED. This file
# already draws that line for hexes ("the palette ramps are token definitions
# themselves, not uses of one"); the shadow SCALE in tailwind.config.js is the
# same thing written in the black-wash spelling -- `rgb(0 0 0 / 0.1)` there IS
# Tailwind's shadow scale, which is what --shadow-* is built from.
BACKDROP_EXEMPT = ('tailwind.config.js',)

BACKDROP_RE = re.compile(
    r'bg-black/\d+|rgba\(\s*0\s*,\s*0\s*,\s*0\s*,\s*[0-9.]+\s*\)|rgb\(\s*0\s+0\s+0\s*/\s*[0-9.%]+\s*\)'
)

MAPPING = [
    ('bg-white', 'bg-surface   (floating panel: bg-popover)'),
    ('text-red-500', 'text-danger'),
    ('text-amber-500 / -600', 'text-warn'),
    ('text-green-600', 'text-success'),
    ('bg-gray-50 / -100', 'bg-canvas / bg-surface-2'),
    ('border-gray-100 / -200', 'border-line'),
    ('text-gray-800', 'text-fg'),
    ('text-gray-700 / -600', 'text-fg-2'),
    ('text-gray-400 / -300', 'text-fg-faint'),
    ('hover:bg-gray-100', 'hover:bg-surface-2'),
]

# --- Chrome hexes (T813) ----------------------------------------------------
# The class-name rule above cannot see `style={{ background: '#f3f4f6' }}`, and
# that blind spot is exactly why three chips in hooks/useTableData.jsx survived
# the whole T757/T760/T762 series and had to be found by hand (T764).
#
# Matching is by VALUE, not by syntactic position: chasing `style={{...}}` with
# a regex breaks on multi-line objects, on hoisted `const chipBg = '#fff'`, and
# on SVG `fill=`. A value whitelist has the opposite failure mode -- it can only
# miss an exotic grey, never invent a hit -- and it draws the family boundary in
# the one place that survives a refactor:
#
#   1. chrome    -- greys/whites below. They have a token. They are the bug.
#   2. semantics -- error / warning / success. NO LONGER absent (T1490): they are
#                   in the map below, because each now HAS a token and the
#                   literal is the one spelling that cannot follow the theme.
#                   The accent (#f47c20) and the chip hues stay out: the accent
#                   is per-tenant and its literal appears in the token
#                   definitions, and chip hues are DATA (Baserow option colours),
#                   not a style choice this repo makes.
#   3. data      -- Baserow option colours, tenant config, `?? '#e5e7eb'`
#                   fallbacks. A chrome-valued fallback DOES get flagged; it is
#                   a value, not a style, so it belongs in the baseline or gets
#                   the allow marker on its line.
#
# Deliberately absent as well: the dark surfaces (#1b2739, #262629, ...) and the
# palette ramps, which are token definitions themselves, not uses of one.
HEX_RE = re.compile(r'(?<![0-9a-zA-Z#])#([0-9a-fA-F]{3,8})(?![0-9a-fA-F])')

# `var(--line, #e5e7eb)` is NOT the bug: the declaration already rides the token,
# and the hex is a fallback that only fires if the var is undefined -- which it
# never is, since index.css defines all of them on :root. Counting those made the
# baseline lie loudly: ApiTokensPanel.jsx showed 21 "literals" of which almost all
# were fallbacks, i.e. a file that had already been migrated looked like one of
# the worst offenders. The fallback is blanked before scanning so the number
# means what it says. (Two passes so one level of nesting -- var(--a, var(--b,
# #fff)) -- is covered as well.)
VAR_FALLBACK_RE = re.compile(r'(var\(\s*--[\w-]+\s*,)([^()]*)(\))')


def strip_var_fallbacks(line):
    for _ in range(2):
        line, count = VAR_FALLBACK_RE.subn(
            lambda m: m.group(1) + ' ' * len(m.group(2)) + m.group(3), line)
        if not count:
            break
    return line

CHROME_HEX = {
    # semantics (T1490) -- each of these has a token that changes with the theme
    '#dc2626': 'var(--danger)   (class: text-danger)',
    '#ef4444': 'var(--danger)   (class: text-danger)',
    '#d97706': 'var(--warn)     (class: text-warn)',
    '#b45309': 'var(--warn)     (class: text-warn)',
    '#16a34a': 'var(--success)  (class: text-success)',
    # surfaces
    '#ffffff': 'var(--surface)  (floating panel: var(--popover))',
    '#fafafa': 'var(--canvas)',
    '#f9fafb': 'var(--canvas)',
    '#f8fafc': 'var(--canvas)',
    '#f5f5f5': 'var(--surface-2)',
    '#f4f4f5': 'var(--surface-2)',
    '#f3f4f6': 'var(--surface-2)',
    '#f1f5f9': 'var(--surface-2)',
    '#eeeeee': 'var(--surface-2)',
    # lines
    '#e5e7eb': 'var(--line)',
    '#e2e8f0': 'var(--line)',
    '#e5e5e5': 'var(--line)',
    '#e4e4e7': 'var(--line)',
    '#dddddd': 'var(--line)',
    '#d1d5db': 'var(--line-2)',
    '#cbd5e1': 'var(--line-2)',
    '#d4d4d4': 'var(--line-2)',
    '#d4d4d8': 'var(--line-2)',
    '#cccccc': 'var(--line-2)',
    '#bbbbbb': 'var(--line-2)',
    # foreground ladder
    '#9ca3af': 'var(--fg-faint)',
    '#94a3b8': 'var(--fg-faint)',
    '#a3a3a3': 'var(--fg-faint)',
    '#a1a1aa': 'var(--fg-faint)',
    '#aaaaaa': 'var(--fg-faint)',
    '#999999': 'var(--fg-faint)',
    '#888888': 'var(--fg-faint)',
    '#6b7280': 'var(--fg-faint)',
    '#64748b': 'var(--fg-faint)',
    '#737373': 'var(--fg-faint)',
    '#71717a': 'var(--fg-faint)',
    '#777777': 'var(--fg-faint)',
    '#666666': 'var(--fg-muted)',
    '#4b5563': 'var(--fg-muted)',
    '#475569': 'var(--fg-muted)',
    '#525252': 'var(--fg-muted)',
    '#52525b': 'var(--fg-muted)',
    '#555555': 'var(--fg-muted)',
    '#374151': 'var(--fg-2)',
    '#334155': 'var(--fg-2)',
    '#404040': 'var(--fg-2)',
    '#3f3f46': 'var(--fg-2)',
    '#444444': 'var(--fg-2)',
    '#333333': 'var(--fg-2)',
    '#1f2937': 'var(--fg)',
    '#1e293b': 'var(--fg)',
    '#111827': 'var(--fg)',
    '#0f172a': 'var(--fg)',
    '#222222': 'var(--fg)',
    '#111111': 'var(--fg)',
    '#000000': 'var(--fg)',
}


# Files whose surfaces are dark in BOTH themes, on purpose: media lightboxes
# sitting on an rgba(0,0,0,.6) backdrop, and the WebGL/canvas viewers that have
# no CSS var to read in the first place. Their greys are the *correct* colours
# against that backdrop -- mapping #111827 to var(--surface) here would turn the
# file preview into a white panel in light mode. So they are skipped entirely
# rather than baselined: a baseline entry reads as "debt, burn it down", and
# burning this one down is the regression, not the fix (T813).
DARK_BY_DESIGN = (
    'src/components/FilePreviewModal.jsx',
    'src/components/PdfViewer.jsx',
    'src/widgets/CadViewer/',
)


def is_dark_by_design(rel):
    return any(rel == entry or rel.startswith(entry) for entry in DARK_BY_DESIGN)


def canonical_hex(digits):
    """`fff` / `FFFFFF` / `ffffff80` -> `#ffffff`. None if not a colour."""
    digits = digits.lower()
    if len(digits) in (3, 4):
        digits = ''.join(ch * 2 for ch in digits[:3])
    elif len(digits) in (6, 8):
        digits = digits[:6]
    else:
        return None
    return '#' + digits


def strip_comments(lines):
    """Blank out // and /* */ comments while preserving line numbering.

    Deliberately naive -- it does not track string literals, so a `//` inside a
    quoted string ends that line early. That direction is safe: it can only hide
    a literal, never invent one, and a class name is not written after a `//` in
    a string in practice. `://` is skipped so URLs survive.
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



# --- T1494: white text ON the accent ---------------------------------------
# The accent is light in dark mode and its foreground token goes dark with it,
# so a hardcoded white label disappears there. This is deliberately NARROW: it
# fires only when an accent background and a white foreground meet in the SAME
# place, because white on every other background in this repo is correct.
#
# Four spellings of the background, because the debt had four and a rule that
# knows one is a rule the next writer walks around: the token (`bg-accent`),
# the arbitrary form (`bg-[var(--accent)]`), the inline variable
# (`background: 'var(--accent)'`) and the imported constant
# (`background: ACCENT`, fieldEditor/constants.js). The last one is why the
# audit's greps missed FormulaPanel.jsx for three passes.
ACCENT_BG_RE = re.compile(
    r"bg-accent(?![\w-])|bg-\[var\(--accent\)\]"
    r"|background:\s*'var\(--accent[^']*'|background:\s*ACCENT\b"
)
WHITE_FG_RE = re.compile(
    r"text-white(?![\w-])|color:\s*'(?:white|#fff|#ffffff)'"
)


def accent_white_hits(lines):
    """[(line_no, source)] where a white foreground sits on the accent.

    The unit is the JSX OPENING TAG, not the line and not the style object,
    because the debt came in three shapes and each defeats a narrower reading:

        <b className="bg-accent text-white">        one line
        <b style={{ background: ACCENT,             style object over lines
                    color: 'white' }}>
        <b className="... text-white"               className and style on
           style={{ background: ACCENT }}>          DIFFERENT lines

    A line scan misses the second and third; a style-object scan misses the
    third, because the white lives in className, outside the braces. All three
    were live in this repo -- the last one in ViewAsMenu, found by another
    session after my own first two passes came back clean.
    """
    text = '\n'.join(lines)
    starts = [m.start() for m in re.finditer(r'<[A-Za-z][\w.]*', text)]
    line_of = []
    n = 1
    for ch in text:
        line_of.append(n)
        if ch == '\n':
            n += 1
    line_of.append(n)
    hits, seen = [], set()
    for start in starts:
        depth, i, end = 0, start, None
        while i < len(text) and i - start < 4000:
            c = text[i]
            if c == '{':
                depth += 1
            elif c == '}':
                depth -= 1
            elif c == '>' and depth == 0 and i > start:
                end = i
                break
            i += 1
        if end is None:
            continue
        tag = text[start:end]
        if tag.lstrip('<').startswith('!') or '\n' in tag[:0]:
            continue
        if ACCENT_BG_RE.search(tag) and WHITE_FG_RE.search(tag):
            m = WHITE_FG_RE.search(tag)
            ln = line_of[start + m.start()]
            if ln not in seen:
                seen.add(ln)
                hits.append((ln, lines[ln - 1].strip()[:110]))
    return sorted(hits)


def scan(abs_path):
    """Return [(line_no, literal, source_line)] for one file."""
    with open(abs_path, encoding='utf-8') as fh:
        lines = fh.read().split('\n')
    hits = []
    for num, (raw, code) in enumerate(zip(lines, strip_comments(lines)), 1):
        if ALLOW_MARKER in raw:
            continue
        for match in LITERAL_RE.finditer(code):
            hits.append((num, match.group(0), raw.strip()[:110]))
        for match in HEX_RE.finditer(strip_var_fallbacks(code)):
            if CHROME_HEX.get(canonical_hex(match.group(1))):
                hits.append((num, match.group(0), raw.strip()[:110]))
        if not abs_path.endswith(BACKDROP_EXEMPT):       # T1489
            for match in BACKDROP_RE.finditer(code):
                hits.append((num, match.group(0), raw.strip()[:110]))
    for num, src in accent_white_hits(lines):          # T1494
        if ALLOW_MARKER in lines[num - 1]:
            continue
        hits.append((num, 'white-on-accent', src))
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


def regen(root, baseline_path, only=None):
    """Rebuild the baseline. With `only` (a set of paths relative to frontend/),
    recompute JUST those entries and leave every other line exactly as it was.

    ⚠ T1803: WITHOUT `only` THIS REWRITES THE WHOLE FILE, AND THAT IS NOT WHAT
    SOMEBODY ASKING FOR ONE FILE MEANS. Measured 2026-09-20 (T1802): a regen
    asked for a single component produced 69 insertions and 84 deletions across
    126 files -- i.e. other sessions' literals, added and removed under the
    commit of whoever happened to run it. Either direction is wrong: a silently
    RAISED number is the one thing this ratchet exists to forbid, and a silently
    LOWERED one turns red in the next author's face for something they did not do.
    The sibling gate `check_function_size.py --regen <file>` already scoped itself
    to the file given, so a person who has used that one has every reason to
    expect the same here -- which is what makes this quiet rather than obvious.
    """
    rows = []
    for rel in sorted(all_frontend_files(root)):
        if is_dark_by_design(rel):
            continue
        hits = scan(os.path.join(root, 'frontend', rel))
        if hits:
            rows.append((len(hits), rel))
    if only is not None:
        # ⚠ ORDER IS PRESERVED LINE BY LINE, AND THAT IS THE ACTUAL FIX. Scoping the
        # recomputation is not enough: re-sorting rewrites the whole file even when
        # every number is identical. Measured 2026-09-20 -- a WHOLE-TREE regen on an
        # unchanged tree produced 69 insertions and 69 deletions with ZERO values
        # changed, because the file on disk is not in the order the sort emits. That
        # is where T1802's "126 files touched" came from: churn, not other people's
        # thresholds. A 138-line diff nobody can read is still bad -- it makes review
        # impossible and would bury a real number moving among the noise -- but it is
        # a different (smaller) sin than the one first reported, and the ticket says so.
        fresh = {rel: n for n, rel in rows if rel in only}
        out, seen = [], set()
        with open(baseline_path, encoding='utf-8') as fh:
            for line in fh:
                if line.startswith('#') or not line.strip():
                    out.append(line)
                    continue
                parts = line.split(None, 1)
                if len(parts) != 2:
                    out.append(line)
                    continue
                rel = parts[1].strip()
                if rel not in only:
                    out.append(line)                  # verbatim, including its place
                    continue
                seen.add(rel)
                if rel in fresh:                      # still has literals -> new count
                    out.append('%d %s\n' % (fresh[rel], rel))
                # dropped to zero -> the line simply disappears
        for rel in sorted(set(fresh) - seen):         # newly over zero -> append
            out.append('%d %s\n' % (fresh[rel], rel))
        with open(baseline_path, 'w', encoding='utf-8') as fh:
            fh.writelines(out)
        print('check_color_tokens: baseline updated for %d file(s); every other '
              'entry kept verbatim, in place' % len(only))
        return 0

    total = sum(n for n, _ in rows)
    with open(baseline_path, 'w', encoding='utf-8') as fh:
        fh.write('# Raw colour literals still present per file (T789 classes,\n')
        fh.write('# T813 chrome hexes in inline styles -- one count, one ratchet).\n')
        fh.write('# Format: <count> <path relative to frontend/>\n')
        fh.write('# This is DEBT, not permission. edablo-lint fails a file that\n')
        fh.write('# exceeds its number; a file that drops below it should be\n')
        fh.write('# locked in here (check_color_tokens.py --regen).\n')
        fh.write('# Canonical replacements: INSTRUKCJA.md, Key learnings.\n')
        fh.write('# Absent on purpose (dark by design, NOT debt -- tokenising\n')
        fh.write('# them turns a lightbox white in light mode): %s\n'
                 % ', '.join(DARK_BY_DESIGN))
        for count, rel in sorted(rows, key=lambda r: (-r[0], r[1])):
            fh.write('%d %s\n' % (count, rel))
    print('check_color_tokens: baseline rebuilt -- %d literal(s) in %d file(s)'
          % (total, len(rows)))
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
            print('check_color_tokens: cannot resolve repo root', file=sys.stderr)
            return 2
    baseline_path = os.path.join(root, 'backend', 'scripts', BASELINE_NAME)

    if args.regen:
        # T1803: files given -> scope the regen to them. No files -> whole tree,
        # which stays a deliberate act rather than a side effect of asking about one.
        only = None
        if args.files:
            only = {os.path.relpath(os.path.abspath(f), os.path.join(root, 'frontend'))
                    for f in args.files}
        return regen(root, baseline_path, only=only)

    # T1490: with no files this used to iterate an empty list and exit 0 --
    # "checked nothing" and "found nothing" looked identical, and both read as a
    # pass. Exit 2 says NO DATA, which is neither. edablo-lint always passes
    # files, so nothing about the wired-up path changes.
    if not args.files:
        print('check_color_tokens: no files given -- nothing checked '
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
        if is_dark_by_design(rel):
            print('check_color_tokens: %s is dark by design -- its greys are '
                  'correct on a black backdrop, do not tokenise them' % rel)
            continue
        hits = scan(abs_path)
        allowed = baseline.get(rel, 0)
        if len(hits) > allowed:
            failures.append((rel, allowed, hits))
        elif len(hits) < allowed:
            improved.append((rel, allowed, len(hits)))

    for rel, allowed, now in improved:
        print('check_color_tokens: %s is down to %d literal(s) (baseline %d) -- '
              'lock it in with --regen' % (rel, now, allowed))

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
            print('check_color_tokens: no frontend .js/.jsx in this set -- nothing checked '
                  '(%d path(s) skipped)' % skipped)
            return 0
        print('check_color_tokens: OK (%d file(s) checked%s, %d baselined)'
              % (scanned, ', %d skipped' % skipped if skipped else '',
                 len(baseline)))
        return 0

    print('')
    print('check_color_tokens: raw colour literals added (T789)')
    for rel, allowed, hits in failures:
        print('  %s -- %d literal(s), baseline %d' % (rel, len(hits), allowed))
        for num, literal, source in hits:
            print('      L%-5d %-18s %s' % (num, literal, source))
    print('')
    print('  Canonical replacements (INSTRUKCJA.md, Key learnings):')
    for literal, token in MAPPING:
        print('      %-24s -> %s' % (literal, token))

    seen_hex = []
    for _, _, hits in failures:
        for _, literal, _ in hits:
            if literal.startswith('#'):
                key = canonical_hex(literal[1:])
                if key and key not in seen_hex:
                    seen_hex.append(key)
    if seen_hex:
        print('')
        print('  Chrome hexes hit above (T813) -- inline style, not a class:')
        for key in seen_hex:
            print('      %-24s -> %s' % (key, CHROME_HEX[key]))
        print('      (semantic reds/greens and Baserow option colours are not')
        print('       listed here at all -- they are values, and stay literals)')
    print('')
    print('  A literal in dark has no bridge at all; in light it resolves to the')
    print('  pre-T266 ink value, one rung lighter than its neighbours on the alias.')
    print('  If one is genuinely required, put %s in a comment' % ALLOW_MARKER)
    print('  on that line. Do not raise the baseline by hand to get past this.')
    return 1


if __name__ == '__main__':
    sys.exit(main())
