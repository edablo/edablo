#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Ratchet + hard gate for corner radii in the frontend (T958).

Why this exists: `rounded-*` was picked per file, by whoever wrote it, with no
rule to copy. The result was not five *sizes* -- sizes are fine -- but the SAME
surface class rendered at two radii:

  * menus   -- 36 popovers on rounded-xl (12 px) next to 12 on rounded-lg (8 px),
               a 50% difference on an object the user opens dozens of times a day
               (fixed in S1),
  * modals  -- ten centred dialogs on rounded-2xl (16 px) and ten on rounded-xl,
               split with no rule at all (fixed in S2).

The scale, and the reason it has three steps and not two: radius follows BOX
SIZE, so a control, a menu and a window are meant to differ.

     8 px  lg     control -- button, input, chip
    12 px  xl     menu, dropdown, popover, tooltip, floating panel
    16 px  2xl    modal, overlay -- a centred box with a backdrop
    full          identity shape -- avatar, dot, badge. Exempt from the T210
                  slider on purpose (index.css), so it is allowed everywhere.
    none          deliberate square corner, allowed everywhere.

Retired: md (6 px), sm (2 px), bare `rounded` (4 px), 3xl (24 px). Not because
they are ugly -- 6 next to 8 is a 2 px difference nobody sees on its own -- but
because four near-identical values give the next author nothing to copy, which
is what produced the two collisions above.

TWO RULES, deliberately different in strength:

  A. SCALE (ratchet). Any radius outside the scale is counted per file against
     radius_tokens_baseline.txt. New code cannot add one; the ~250 that already
     exist stay put until someone burns them down. Same shape as the colour
     ratchet (T789) and the ESLint baseline (T125).

  B. SURFACE (hard, no baseline). A line carrying `bg-popover` -- the token that
     MEANS "this is a floating surface" -- may not also carry a radius below xl.
     That is the S1 collision, stated so it cannot come back. Deliberately keyed
     on bg-popover and nothing else.

     Two false-positive families exist, and both take the allow marker rather
     than a weaker rule -- there are five of them in the whole app, each with a
     one-line reason on its own line:

       * DRAG GHOSTS -- a chip that follows the cursor (pointerDrag,
         ViewTabs DragOverlay, FilterControl MiniPreview). Opaque background, so
         bg-popover, but by size a control.
       * CONTROLS PAINTED WITH THE POPOVER TOKEN -- a button that uses
         bg-popover to stand out (excelImport FieldPicker trigger, UpdateToast
         Refresh). The token is a colour choice there, not a claim about role.

     The rule stays hard despite them: weakening it to a ratchet would let the
     S1 collision creep back one popover at a time, which is exactly how it got
     there the first time.

What this gate does NOT check, on purpose: the modal rule from S2. "Modal" is a
BEHAVIOUR -- centred box plus a backdrop that owns the screen -- and the nearest
textual proxy, shadow-2xl, is a depth choice, not a role. Three sites in S2 proved
it: an anchored IconPicker dropdown, and the
draggable WidgetPickerPanel and its nested confirm all carry shadow-2xl and are
correctly NOT modals. A gate on the shadow would have swept every one of them
wrongly. So the modal rule lives in INSTRUKCJA.md, where a human applies it.

Usage (normally invoked by edablo-lint, not by hand):
    check_radius_tokens.py --root <repo-root> src/components/Foo.jsx ...
    check_radius_tokens.py --root <repo-root> --regen      # rebuild baseline

Exit: 0 = every file within baseline and no surface violation, 1 = otherwise.
"""

import argparse
import os
import re
import subprocess
import sys

BASELINE_NAME = 'radius_tokens_baseline.txt'
ALLOW_MARKER = 'edablo-lint-allow-radius'

# `rounded`, `rounded-lg`, `rounded-t-md`, `rounded-bl-sm`, ...
# The size group is optional: a bare `rounded` is Tailwind's DEFAULT (4 px), so
# it is a value like any other and has to be classified, not skipped.
# The tail lookahead drops arbitrary values (`rounded-[7px]`): those are an
# explicit opt-out of the scale, not an accident, and there is nothing to
# suggest replacing them with.
RADIUS_RE = re.compile(
    r'\brounded'
    r'(?:-(?:t|b|l|r|s|e|tl|tr|bl|br|ss|se|es|ee))?'
    r'(?:-(none|sm|md|lg|xl|2xl|3xl|full))?'
    r'(?![-\[\w])'
)

# --- T963 S3: the SECOND radius system -------------------------------------
# A radius written in an inline style still has to ride the T210 slider, so the
# codebase spells it `calc(<N>px * var(--radius-factor, 1))`. That form is
# correct about the slider and completely invisible to the class regex above --
# which is how ButtonDropdown drew a menu at 8 px, four short of the menu step,
# and passed this gate while doing it.
#
# 297 of these exist and they use thirteen different values (2, 3, 4, 5, 6, 7,
# 8, 9, 10, 12, 14, 16, 20). Only three sit on the scale, so the same ratchet
# applies: the px value is classified exactly like a class would be.
#
# Identity shapes are NOT written this way -- `borderRadius: 999` / `9999` /
# `'50%'` carry no calc() because they are deliberately exempt from the slider
# (index.css, T210) -- so this pattern never matches one and needs no exception.
INLINE_RADIUS_RE = re.compile(
    r'borderRadius:\s*[\'"`]?\s*calc\(\s*([0-9.]+)px\s*\*\s*var\(\s*--radius-factor'
)

# T1496: the THIRD spelling, and the one this gate could not see at all. The
# pattern above requires `calc(... * var(--radius-factor))`, so a radius written
# as a bare number -- `borderRadius: 2` -- matched nothing and passed in silence.
# DESIGN_style states as fact that "inline'y bez calc() nie istnieja (sprawdzone,
# zostaja tylko 999/9999/50%)", and it was true when measured; it stopped being
# true on 2026-09-02 (Timeline's milestone diamond) and nothing said so, because
# the instrument that would have said so was blind to the form. A bare number is
# worse than an off-scale one: it is outside the roundness SLIDER entirely, so at
# --radius-factor 0 (square corners, a real setting) that one shape stays round.
#
# Identity shapes stay exempt, and they exempt themselves by their own spelling:
# `999` / `9999` are listed below, and `'50%'` cannot match because `%` is
# neither `px` nor a terminator.
BARE_RADIUS_RE = re.compile(
    r'borderRadius:\s*[\'"`]?\s*([0-9]+(?:\.[0-9]+)?)(?:px)?[\'"`]?\s*[,}\n]'
)

# Deliberately outside the slider (index.css, T210): a pill and a circle are
# identity shapes, not corner style.
IDENTITY_RADII = {'999', '9999'}

# px value -> the scale step it corresponds to. Mirrors tailwind.config.js.
INLINE_ON_SCALE = {'8': 'lg', '12': 'xl', '16': '2xl'}

ON_SCALE = {'lg', 'xl', '2xl', 'full', 'none'}

# Human-readable name for the size captured (None == Tailwind DEFAULT).
PX = {None: '4px (bare `rounded`)', 'sm': '2px', 'md': '6px', '3xl': '24px'}

MAPPING = [
    ('rounded / rounded-sm / rounded-md', 'rounded-lg    control: button, input, chip'),
    ('(a floating list or bubble)', 'rounded-xl    menu, dropdown, popover, tooltip'),
    ('(a centred box with a backdrop)', 'rounded-2xl   modal, overlay'),
    ('rounded-3xl', 'rounded-2xl   nothing in the app is softer than a modal'),
]

# The token that means "floating surface". Rule B is keyed on this one string
# rather than on a list of component names, so it keeps working when a new
# popover is written in a file this gate has never seen.
#
# T963 S3: read in BOTH spellings. `bg-popover` is the class; `var(--popover)`
# is the same token used from an inline style, which is how ButtonDropdown and
# fifteen other surfaces are written -- RowContextMenu is drawn entirely that
# way and this gate could not see it at all.
SURFACE_TOKEN = 'bg-popover'
SURFACE_TOKEN_INLINE = 'var(--popover)'

# T1594: the SECOND way this codebase says "this box floats over the page", and
# the one the rule could not see. A menu drawn on `bg-surface` carries no popover
# token at all, so `widgets/Timeline/UnscheduledPanel.jsx` sat at rounded-lg
# (8 px) for a week where the scale says xl (12), with this gate green the whole
# time. T1493 fixed that panel by hand; nothing stopped the next one.
#
# WHY THESE TWO GET A BASELINE AND THE POPOVER PAIR DOES NOT. Measured before
# writing a line: under the popover markers the hard rule stands at ZERO
# violations, and under the shadow markers at 26 in 21 files. Giving the whole
# rule a baseline would weaken a guarantee that is already met; giving the NEW
# markers one lets them start guarding new code on day one while the existing
# debt is paid off file by file. The baseline may SHRINK, never grow -- the same
# contract as the off-scale ratchet above.
SHADOW_SURFACE = ('shadow-menu', 'var(--shadow-menu)')
SURFACE_BASELINE_NAME = 'radius_surface_baseline.txt'

SURFACE_MIN = {'xl', '2xl', 'full'}
# Same floor for the inline spelling: below 12 px a floating surface is wrong.
SURFACE_MIN_PX = 12.0


def strip_comments(lines):
    """Blank out // and /* */ comments while preserving line numbering.

    Same deliberately naive approach as check_color_tokens.py: it does not track
    string literals, so a `//` inside a quoted string ends that line early. The
    direction is safe -- it can hide a radius, never invent one -- and prose like
    "rounded corners" in a comment would otherwise be counted as a class.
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
    """Return (off_scale_hits, surface_hits) for one file.

    off_scale_hits: [(line_no, class_text, size, source)]  -- rule A, ratcheted
    surface_hits:   [(line_no, class_text, size, source)]  -- rule B, hard
    """
    with open(abs_path, encoding='utf-8') as fh:
        lines = fh.read().split('\n')
    off_scale, surface, shadow = [], [], []
    for num, (raw, code) in enumerate(zip(lines, strip_comments(lines)), 1):
        if ALLOW_MARKER in raw:
            continue
        on_surface = (SURFACE_TOKEN in code) or (SURFACE_TOKEN_INLINE in code)
        on_shadow = any(k in code for k in SHADOW_SURFACE)
        for match in RADIUS_RE.finditer(code):
            size = match.group(1)
            entry = (num, match.group(0), size, raw.strip()[:110])
            if size not in ON_SCALE:
                off_scale.append(entry)
            # A nested pill or dot inside a popover is fine, so only a radius
            # BELOW xl counts as the surface itself being wrong.
            if size not in SURFACE_MIN:
                if on_surface:
                    surface.append(entry)
                elif on_shadow:
                    shadow.append(entry)
        # T1496: a radius that never reaches the slider at all.
        for match in BARE_RADIUS_RE.finditer(code):
            px = match.group(1)
            if px in IDENTITY_RADII:
                continue
            entry = (num, 'bare %s (no calc -- outside the slider)' % px, None,
                     raw.strip()[:110])
            off_scale.append(entry)
            if float(px) < SURFACE_MIN_PX:
                if on_surface:
                    surface.append(entry)
                elif on_shadow:
                    shadow.append(entry)

        # T963 S3: the same two questions asked of the inline spelling.
        for match in INLINE_RADIUS_RE.finditer(code):
            px = match.group(1)
            step = INLINE_ON_SCALE.get(px)
            entry = (num, 'calc(%spx)' % px, step, raw.strip()[:110])
            if step is None:
                off_scale.append(entry)
            if float(px) < SURFACE_MIN_PX:
                if on_surface:
                    surface.append(entry)
                elif on_shadow:
                    shadow.append(entry)
    return off_scale, surface, shadow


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
    for rel in sorted(all_frontend_files(root)):
        hits, _, _ = scan(os.path.join(root, 'frontend', rel))
        if hits:
            rows.append((len(hits), rel))
    total = sum(n for n, _ in rows)
    with open(baseline_path, 'w', encoding='utf-8') as fh:
        fh.write('# Off-scale corner radii still present per file (T958).\n')
        fh.write('# On the scale: lg (control) / xl (menu, popover) /\n')
        fh.write('# 2xl (modal, overlay) / full / none. Everything else --\n')
        fh.write('# bare `rounded` (4px), sm (2px), md (6px), 3xl (24px) -- lands here.\n')
        fh.write('# Format: <count> <path relative to frontend/>\n')
        fh.write('# This is DEBT, not permission. edablo-lint fails a file that\n')
        fh.write('# exceeds its number; a file that drops below it should be\n')
        fh.write('# locked in here (check_radius_tokens.py --regen).\n')
        fh.write('# The SURFACE rule under the POPOVER markers (bg-popover /\n')
        fh.write('# var(--popover) may not be below xl) is NOT baselined -- it\n')
        fh.write('# fails everywhere, always, and stands at zero. The same rule\n')
        fh.write('# under the SHADOW markers (T1594) has its own file,\n')
        fh.write('# radius_surface_baseline.txt, because that family arrived\n')
        fh.write('# with 26 existing sites and a hard rule would have stopped\n')
        fh.write('# the fleet rather than guarded it.\n')
        for count, rel in sorted(rows, key=lambda r: (-r[0], r[1])):
            fh.write('%d %s\n' % (count, rel))
    print('check_radius_tokens: baseline rebuilt -- %d off-scale radius(es) in '
          '%d file(s)' % (total, len(rows)))

    # T1594: the shadow-surface baseline is rebuilt in the same pass. Kept in a
    # SEPARATE file from the off-scale ratchet because the two answer different
    # questions -- "is this radius on the scale" and "is this floating surface
    # below xl" -- and mixing them would make a line in one look like permission
    # for the other.
    srows = []
    for rel in sorted(all_frontend_files(root)):
        _, _, shadow_hits = scan(os.path.join(root, 'frontend', rel))
        if shadow_hits:
            srows.append((len(shadow_hits), rel))
    spath = os.path.join(root, 'backend', 'scripts', SURFACE_BASELINE_NAME)
    with open(spath, 'w', encoding='utf-8') as fh:
        fh.write('# Floating surfaces marked by shadow-menu / var(--shadow-menu)\n')
        fh.write('# that still carry a radius below xl (T1594).\n')
        fh.write('#\n')
        fh.write('# WHY A SEPARATE FILE AND NOT THE OTHER BASELINE: that one answers\n')
        fh.write('# "is this radius on the scale", this one answers "is this floating\n')
        fh.write('# surface below xl". A file listed there is not permitted here.\n')
        fh.write('#\n')
        fh.write('# WHY A BASELINE AT ALL, when the popover half of this rule has\n')
        fh.write('# none: measured 2026-09-07, the popover markers stand at ZERO\n')
        fh.write('# violations and the shadow markers at 26 in 21 files. A hard\n')
        fh.write('# rule would have stopped the whole fleet on its first push.\n')
        fh.write('# This list may SHRINK, never grow.\n')
        fh.write('# Format: <count> <path relative to frontend/>\n')
        for count, rel in sorted(srows, key=lambda r: (-r[0], r[1])):
            fh.write('%d %s\n' % (count, rel))
    print('check_radius_tokens: shadow-surface baseline rebuilt -- %d site(s) in '
          '%d file(s)' % (sum(n for n, _ in srows), len(srows)))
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
            print('check_radius_tokens: cannot resolve repo root', file=sys.stderr)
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
        print('check_radius_tokens: no files given -- nothing checked '
              '(pass files, or --regen to rebuild the baseline)', file=sys.stderr)
        return 2

    baseline = load_baseline(baseline_path)
    failures = []
    surfaces = []
    shadow_over = []      # T1594: shadow-surface sites ABOVE this file's baseline
    shadow_paid = []      # ... and below it, which is the debt being paid
    improved = []
    surface_baseline = load_baseline(
        os.path.join(root, 'backend', 'scripts', SURFACE_BASELINE_NAME))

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
        hits, surface_hits, shadow_hits = scan(abs_path)
        if surface_hits:
            surfaces.append((rel, surface_hits))
        s_allowed = surface_baseline.get(rel, 0)
        if len(shadow_hits) > s_allowed:
            shadow_over.append((rel, s_allowed, shadow_hits))
        elif len(shadow_hits) < s_allowed:
            shadow_paid.append((rel, s_allowed, len(shadow_hits)))
        allowed = baseline.get(rel, 0)
        if len(hits) > allowed:
            failures.append((rel, allowed, hits))
        elif len(hits) < allowed:
            improved.append((rel, allowed, len(hits)))

    for rel, allowed, now in improved:
        print('check_radius_tokens: %s is down to %d off-scale radius(es) '
              '(baseline %d) -- lock it in with --regen' % (rel, now, allowed))
    for rel, allowed, now in shadow_paid:
        print('check_radius_tokens: %s is down to %d floating surface(s) below xl '
              '(baseline %d) -- lock it in with --regen' % (rel, now, allowed))

    if not failures and not surfaces and not shadow_over:
        # T1597: `scanned == 0` here is NOT an error, and that is a deliberate
        # limit of what this gate can know. edablo-lint hands every gate the
        # SAME file list, unfiltered, so a backend-only commit legitimately
        # arrives with no .js/.jsx in it -- refusing would fail the lint for
        # touching a Python file. What it must not do is look identical to a
        # clean run of 300 files, which is KL-682 exactly. So it says which
        # of the two happened, the way check_dead_imports already does for
        # the mirror case.
        if not scanned:
            print('check_radius_tokens: no frontend .js/.jsx in this set -- nothing checked '
                  '(%d path(s) skipped)' % skipped)
            return 0
        # T1594: name BOTH ledgers. One "baselined" number would hide the fact
        # that this gate now carries two separate debts with two different
        # contracts, and T1597's whole point is that a gate says what it looked at.
        print('check_radius_tokens: OK (%d file(s) checked%s, %d off-scale baselined, '
              '%d shadow-surface baselined)'
              % (scanned, ', %d skipped' % skipped if skipped else '',
                 len(baseline), len(surface_baseline)))
        return 0

    if shadow_over:
        print('')
        print('check_radius_tokens: a floating surface below rounded-xl, marked by '
              'shadow-menu (T1594)')
        for rel, allowed, hits in shadow_over:
            print('  %s -- %d site(s), baseline %d' % (rel, len(hits), allowed))
            for num, cls, size, source in hits:
                print('      L%-5d %-14s %-22s %s'
                      % (num, cls, PX.get(size, size or ''), source))
        print('')
        print('  `shadow-menu` is the OTHER way this codebase says "this box')
        print('  floats over the page" -- a menu drawn on bg-surface carries no')
        print('  popover token, which is how UnscheduledPanel sat at rounded-lg')
        print('  for a week with this gate green. A floating surface takes')
        print('  rounded-xl; a modal takes rounded-2xl.')
        print('  If the box is NOT a floating surface (a card that merely lifts')
        print('  off the page is not), say so with %s on the line.' % ALLOW_MARKER)

    if surfaces:
        print('')
        print('check_radius_tokens: a floating surface below rounded-xl (T958 S1)')
        for rel, hits in surfaces:
            print('  %s' % rel)
            for num, cls, size, source in hits:
                print('      L%-5d %-14s %-22s %s'
                      % (num, cls, PX.get(size, size or ''), source))
        print('')
        print('  `bg-popover` means "this box floats over the page". A menu, a')
        print('  dropdown and a tooltip are all the same object and all take')
        print('  rounded-xl; a modal takes rounded-2xl. This rule has no')
        print('  baseline -- there were exactly 12 offenders and S1 fixed them.')

    if failures:
        print('')
        print('check_radius_tokens: off-scale corner radius added (T958)')
        for rel, allowed, hits in failures:
            print('  %s -- %d off-scale radius(es), baseline %d'
                  % (rel, len(hits), allowed))
            for num, cls, size, source in hits:
                print('      L%-5d %-14s %-22s %s'
                      % (num, cls, PX.get(size, size or ''), source))
        print('')
        print('  The scale (radius follows box size):')
        for spelled, token in MAPPING:
            print('      %-34s -> %s' % (spelled, token))

    print('')
    print('  Every rounded-* compiles to calc(<base> * var(--radius-factor, 1)),')
    print('  so the 8:12:16 relation survives the corner-roundness slider (T210)')
    print('  at every position including 0. `rounded-full` and `rounded-none` are')
    print('  identity shapes and are allowed anywhere.')
    print('  If an off-scale value is genuinely required, put %s' % ALLOW_MARKER)
    print('  in a comment on that line. Do not raise the baseline by hand.')
    return 1


if __name__ == '__main__':
    sys.exit(main())
