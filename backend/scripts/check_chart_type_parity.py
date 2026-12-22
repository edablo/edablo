#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/check_chart_type_parity.py -- T1527: a chart type the user can
PICK must be drawn on screen and painted on paper.

WHY THIS EXISTS. check_print_parity.py already guards widget and view TYPES, and it
guards them well -- but it compares REGISTRIES (VIEW_RENDERERS, WIDGET_REGISTRY,
RECORD_WIDGET_TYPES) against painter dispatch. A chart type is not a registry entry;
it is a value in the widget's config (`chartType`). So that gate looked straight past
this axis and stayed green for months while `scatter` was offered in the dropdown,
drawn on screen, and printed as BARS -- because pdf_chart.py had no arm for it and
fell through to its `else`.

That is the failure worth naming: not a missing painter, which prints a blank box
somebody reports on day one, but the WRONG painter, which prints a chart that looks
deliberate. A reader cannot tell a scatter that printed as bars from a chart someone
configured as bars.

WHAT IT COMPARES -- three surfaces, each read from the code that PRODUCES it:
  1. what the user can PICK: the options array behind the chartType select in
     frontend/src/components/widgetConfig/viewDisplayCfgs/ChartDisplayCfg.jsx
  2. what the SCREEN draws: the `chartType === '...'` arms in
     frontend/src/widgets/Chart/chartInner.jsx (plus the pie/donut pair it tests
     together, and 'bar', which is the trailing default rather than an arm)
  3. what PAPER paints: the `ctype` arms in backend/pdf_chart.py (same rule for
     'bar', which is that dispatch's `else`)

Deliberately NOT a list kept inside this file, and not a list exported from the
widget for this file to read. Either would be a fourth place to update and would
drift from the dropdown the same way the dropdown drifted from the painter -- the
gate would then be green about its own copy. Every name below is parsed out of the
file that already had to mention it to work.

FAILS when: a pickable type has no screen arm, or no paper arm (the scatter bug), or
when an arm exists for a type nobody can pick (dead branch pretending to be
coverage). Pure text -- no imports of app code, no node, no browser.
"""
import argparse
import os
import re
import sys

CFG = 'frontend/src/components/widgetConfig/viewDisplayCfgs/ChartDisplayCfg.jsx'
SCREEN = 'frontend/src/widgets/Chart/chartInner.jsx'
PAPER = 'backend/pdf_chart.py'

# 'bar' is the fall-through on BOTH sides: the last `return` in chartInner and the
# `else` in pdf_chart. It is covered by construction, so neither file spells it out.
IMPLICIT = {'bar'}


def _no_data(msg):
    """T1661: NO DATA is not a violation, and must not share its exit code.

    Every refusal below used `sys.exit('...')`, which exits 1 -- and 1 means
    "FOUND A VIOLATION" in every other gate here. So a gate that could not be
    invoked, or could not find what it reads, sent the reader hunting a defect
    that does not exist. That is the mirror image of the bug this ticket started
    with (silence + 0 reading as "checked, clean"), and the costlier direction:
    check_beta_in_live and check_print_parity already answer 2 to the same
    question, so the house pattern existed and this file simply predates it.
    Exit 2 says NO DATA, which is neither pass nor fail. A real disagreement
    between screen and paper still returns 1, untouched.
    """
    print(msg, file=sys.stderr)
    raise SystemExit(2)


def _read(root, rel):
    p = os.path.join(root, rel)
    if not os.path.exists(p):
        _no_data('check_chart_type_parity: NO DATA -- missing %s '
                 '(nothing was checked; this is not a violation)' % rel)
    with open(p, encoding='utf-8') as f:
        return f.read()


def pickable(src):
    """The chartType select's own options array."""
    m = re.search(r'value=\{c\.chartType[^}]*\}[^\n]*?options=\{\[(.*?)\]\}', src, re.S)
    if not m:
        _no_data('check_chart_type_parity: NO DATA -- could not find the chartType select in %s.\n'
                 '  The gate reads the dropdown from the code that renders it; if that markup\n'
                 '  moved, point the gate at its new home rather than pasting a list in here.' % CFG)
    return set(re.findall(r"value:\s*'([a-z]+)'", m.group(1)))


def screen_arms(src):
    return set(re.findall(r"chartType === '([a-z]+)'", src)) | IMPLICIT


def paper_arms(src):
    arms = set(re.findall(r"ctype == '([a-z]+)'", src))
    for grp in re.findall(r"ctype in \(([^)]*)\)", src):
        arms |= set(re.findall(r"'([a-z]+)'", grp))
    return arms | IMPLICIT


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', required=True)
    a = ap.parse_args()
    root = a.root
    if not os.path.isabs(root):
        _no_data('check_chart_type_parity: NO DATA -- --root must be absolute (KL-704); '
                 'nothing was checked')

    pick = pickable(_read(root, CFG))
    screen = screen_arms(_read(root, SCREEN))
    paper = paper_arms(_read(root, PAPER))
    if not pick:
        _no_data('check_chart_type_parity: NO DATA -- parsed ZERO pickable types; the gate '
                 'would pass by having looked at nothing (KL-765)')

    bad = []
    for t in sorted(pick - screen):
        bad.append('  %-8s pickable, but Chart/chartInner.jsx has no arm -> falls through to BARS on screen' % t)
    for t in sorted(pick - paper):
        bad.append('  %-8s pickable, but pdf_chart.py has no arm -> PRINTS AS BARS (this was the scatter bug)' % t)
    for t in sorted((screen | paper) - pick - IMPLICIT):
        where = 'screen' if t in screen else ''
        where = (where + '+paper') if t in paper else where
        bad.append('  %-8s drawn (%s) but NOT offered in the dropdown -> dead branch' % (t, where.strip('+')))

    if bad:
        print('check_chart_type_parity: FAIL -- screen and paper disagree about chart types')
        print('\n'.join(bad))
        print('\n  pickable: %s\n  screen:   %s\n  paper:    %s'
              % (', '.join(sorted(pick)), ', '.join(sorted(screen)), ', '.join(sorted(paper))))
        print('\n  A type reaches the user through THREE files. Adding it to one is not adding it.')
        return 1
    print('check_chart_type_parity: OK (%d pickable type(s): %s; screen and paper both cover them)'
          % (len(pick), ', '.join(sorted(pick))))
    return 0


if __name__ == '__main__':
    sys.exit(main())
