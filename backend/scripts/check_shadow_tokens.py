#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Ratchet + hard gate for elevation (shadows) in the frontend (T964).

Why this exists: the app has TWO elevations -- the lift of a floating list and
the lift of a screen-owning dialog -- but it was spelling them with four raw
Tailwind classes (lg 43, xl 34, 2xl 29, sm 34 at the time of counting) plus
~60 hand-typed `boxShadow: '0 ... rgba(...)'` literals. Same disease as radii
before T958: nothing said what "a menu's shadow" IS, so every author picked.

The tokens (T964 S1, index.css :root + html.dark):

  shadow-menu    var(--shadow-menu)   floating list: menu, dropdown, popover,
                                      tooltip, floating card
  shadow-modal   var(--shadow-modal)  screen-owning overlay: centred dialog,
                                      edge drawer

Values equal Tailwind's lg / 2xl verbatim in light mode; dark mode raises them
(45% / 60%) because a 10% black shadow disappears on a dark surface. That
per-mode theming is the reason these are tokens and not classes.

OUT OF SCOPE, allowed everywhere, never counted:
  shadow-sm      a border substitute, not an elevation (ticket call)
  shadow-inner   inset -- a recess, not a lift
  --shadow-*     a CSS variable NAME, i.e. a reference to the token itself
  inline inset / 0 0 ...   ring or glow -- the boxShadow spelling of a border
                            or a focus; recess family, not an elevation
  shadow-none    the deliberate absence
  shadow-[...]   an explicit opt-out of the scale, like rounded-[Npx] in T958

TWO RULES, deliberately different in strength (family shape: T789 colours,
T958 radii, T956 icons):

  A. SCALE (ratchet). Raw elevation classes -- bare `shadow`, md, lg, xl, 2xl --
     and inline boxShadow literals that do not resolve via var(--shadow-*) are
     counted per file against shadow_tokens_baseline.txt. New code cannot add
     one; the stock that exists is declared debt. The ~60 inline literals are
     MOSTLY legitimate different roles (sticky column lift, focus glow, drag
     ghost chrome, PDF page) -- they sit in the baseline not to be converted to
     menu/modal, but to force the conversation about their OWN tokens if they
     ever multiply.

  B. SURFACE (hard, no baseline). A line carrying the `bg-popover` CLASS may
     not also carry a raw elevation class. Every floating surface spelled that
     way was converted in S4 (40 sites), so this starts at zero violations and
     one marker. Known asymmetry, on purpose: the INLINE spelling of the
     surface token (var(--popover)) is NOT hard-ruled here, because a dozen
     var(--popover) panels still carry rgba literals that are honest debt --
     rule A counts them, and promoting the inline side to a hard rule is the
     T963-S3-shaped follow-up once that debt is burned down.

Escape hatch: `edablo-lint-allow-shadow` in a comment ON THE LINE. One exists:
WidgetPickerPanel's draggable tool window -- no backdrop, the page stays live,
so it is neither menu nor modal.

Usage (normally invoked by edablo-lint):
    check_shadow_tokens.py --root <repo-root> src/components/Foo.jsx ...
    check_shadow_tokens.py --root <repo-root> --regen

Exit: 0 = within baseline and no surface violation, 1 = otherwise.
"""

import argparse
import os
import re
import subprocess
import sys

BASELINE_NAME = 'shadow_tokens_baseline.txt'
ALLOW_MARKER = 'edablo-lint-allow-shadow'

# `shadow`, `shadow-lg`, `shadow-menu`, ... The size group is optional because
# bare `shadow` is Tailwind's DEFAULT elevation and has to be classified, not
# skipped. The tail lookahead drops arbitrary values (`shadow-[0_2px...]`).
#
# T1051: the leading (?<!-) drops utilities that merely END in `shadow`. Without
# it `transition-shadow` matched as a bare `shadow` -- \b holds after a hyphen
# too -- and failed the gate on a line that carries no elevation at all. The same
# guard correctly excludes `drop-shadow-*`, which is a FILTER, not a lift. It
# does not weaken the check: a real utility is preceded by whitespace, a quote,
# a backtick, or a variant colon (`hover:shadow-lg`), never by a hyphen.
CLASS_RE = re.compile(
    r'(?<!-)\bshadow'
    r'(?:-(sm|md|lg|xl|2xl|inner|none|menu|modal))?'
    r'(?![-\[\w])'
)
ON_SCALE = {'menu', 'modal', 'sm', 'inner', 'none'}
OFF_LABEL = {None: 'bare `shadow`', 'md': 'shadow-md', 'lg': 'shadow-lg',
             'xl': 'shadow-xl', '2xl': 'shadow-2xl'}

# boxShadow: '<value>' / "<value>" / `<value>` -- ok iff it resolves via a
# shadow token (or is the deliberate absence). Everything else is a literal.
INLINE_RE = re.compile(r'boxShadow:\s*([\'"`])([^\'"`]*)\1')

SURFACE_TOKEN = 'bg-popover'


def strip_comments(lines):
    """Blank // and /* */ comments, preserving line numbering. Same naive
    approach as the sibling gates: a // inside a string ends that line early,
    which can hide a shadow but never invent one."""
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
    """Return (off_scale, surface) hit lists for one file."""
    with open(abs_path, encoding='utf-8') as fh:
        lines = fh.read().split('\n')
    off_scale, surface = [], []
    for num, (raw, code) in enumerate(zip(lines, strip_comments(lines)), 1):
        if ALLOW_MARKER in raw:
            continue
        on_surface = SURFACE_TOKEN in code
        for match in CLASS_RE.finditer(code):
            size = match.group(1)
            if size in ON_SCALE:
                continue
            if code[max(0, match.start() - 2):match.start()] == '--':
                # `--shadow-menu-a` and friends: a CSS VARIABLE NAME, which is
                # a reference to the token -- the thing this gate wants -- not
                # a class. Without this the token registry (theme/display.js)
                # could not name the variables it tunes.
                continue
            entry = (num, OFF_LABEL.get(size, size), raw.strip()[:104])
            off_scale.append(entry)
            if on_surface:
                surface.append(entry)
        for match in INLINE_RE.finditer(code):
            value = match.group(2).strip()
            if value.startswith('var(--shadow-') or value == 'none' or value == '':
                continue
            if value.startswith('inset ') or value.startswith('0 0 '):
                # Ring / glow -- the boxShadow spelling of a border or a
                # focus, a recess-family shape like shadow-inner: not an
                # elevation, so not this gate's business.
                continue
            off_scale.append((num, 'inline literal', raw.strip()[:104]))
    return off_scale, surface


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
        hits, _ = scan(os.path.join(root, 'frontend', rel))
        if hits:
            rows.append((len(hits), rel))
    total = sum(n for n, _ in rows)
    with open(baseline_path, 'w', encoding='utf-8') as fh:
        fh.write('# Off-scale elevations still present per file (T964).\n')
        fh.write('# On the scale: shadow-menu (floating list) / shadow-modal\n')
        fh.write('# (screen-owning overlay). Out of scope, never counted:\n')
        fh.write('# shadow-sm (border substitute), shadow-inner, shadow-none,\n')
        fh.write('# shadow-[...]. Everything else -- bare shadow, md, lg, xl,\n')
        fh.write('# 2xl, and inline boxShadow literals -- lands here.\n')
        fh.write('# The inline literals are mostly DIFFERENT roles (sticky lift,\n')
        fh.write('# focus glow, drag ghost, PDF page); if a role multiplies it\n')
        fh.write('# earns its OWN token, it does not get folded into menu/modal.\n')
        fh.write('# Format: <count> <path relative to frontend/>. Debt, not\n')
        fh.write('# permission; lock progress in with --regen.\n')
        for count, rel in sorted(rows, key=lambda r: (-r[0], r[1])):
            fh.write('%d %s\n' % (count, rel))
    print('check_shadow_tokens: baseline rebuilt -- %d off-scale elevation(s) '
          'in %d file(s)' % (total, len(rows)))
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
            print('check_shadow_tokens: cannot resolve repo root', file=sys.stderr)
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
        print('check_shadow_tokens: no files given -- nothing checked '
              '(pass files, or --regen to rebuild the baseline)', file=sys.stderr)
        return 2

    baseline = load_baseline(baseline_path)
    failures, surfaces, improved = [], [], []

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
        hits, surface_hits = scan(abs_path)
        if surface_hits:
            surfaces.append((rel, surface_hits))
        allowed = baseline.get(rel, 0)
        if len(hits) > allowed:
            failures.append((rel, allowed, hits))
        elif len(hits) < allowed:
            improved.append((rel, allowed, len(hits)))

    for rel, allowed, now in improved:
        print('check_shadow_tokens: %s is down to %d off-scale elevation(s) '
              '(baseline %d) -- lock it in with --regen' % (rel, now, allowed))

    if not failures and not surfaces:
        # T1597: `scanned == 0` here is NOT an error, and that is a deliberate
        # limit of what this gate can know. edablo-lint hands every gate the
        # SAME file list, unfiltered, so a backend-only commit legitimately
        # arrives with no .js/.jsx in it -- refusing would fail the lint for
        # touching a Python file. What it must not do is look identical to a
        # clean run of 300 files, which is KL-682 exactly. So it says which
        # of the two happened, the way check_dead_imports already does for
        # the mirror case.
        if not scanned:
            print('check_shadow_tokens: no frontend .js/.jsx in this set -- nothing checked '
                  '(%d path(s) skipped)' % skipped)
            return 0
        print('check_shadow_tokens: OK (%d file(s) checked%s, %d baselined)'
              % (scanned, ', %d skipped' % skipped if skipped else '',
                 len(baseline)))
        return 0

    if surfaces:
        print('')
        print('check_shadow_tokens: a floating surface on a raw elevation class (T964)')
        for rel, hits in surfaces:
            print('  %s' % rel)
            for num, label, source in hits:
                print('      L%-5d %-16s %s' % (num, label, source))
        print('')
        print('  `bg-popover` means "this box floats over the page"; its lift is')
        print('  shadow-menu (or shadow-modal for a screen-owning overlay). This')
        print('  rule has no baseline -- S4 converted all 40 offenders.')

    if failures:
        print('')
        print('check_shadow_tokens: off-scale elevation added (T964)')
        for rel, allowed, hits in failures:
            print('  %s -- %d off-scale elevation(s), baseline %d'
                  % (rel, len(hits), allowed))
            for num, label, source in hits:
                print('      L%-5d %-16s %s' % (num, label, source))
        print('')
        print('  The scale: shadow-menu = floating list, shadow-modal = screen-')
        print('  owning overlay. shadow-sm / shadow-inner / shadow-none / shadow-[...]')
        print('  are out of scope and always allowed. Inline styles resolve via')
        print("  boxShadow: 'var(--shadow-menu)' or 'var(--shadow-modal)'.")

    print('')
    print('  If a raw value is genuinely required, put %s' % ALLOW_MARKER)
    print('  in a comment on that line. Do not raise the baseline by hand.')
    return 1


if __name__ == '__main__':
    sys.exit(main())
