#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""
Guard for `edablo-widget` (T1553).

Two things rot here, and they rot silently:

  1. The TEMPLATE stops carrying a mechanical DoD point -- someone edits it, drops
     a line, and every widget generated afterwards starts one point short.
  2. An ANCHOR moves. The generator inserts into five registries by matching a
     line; when a registry is reformatted the match fails. It fails LOUDLY at
     generation time, which is the right behaviour -- but the author finds out
     while trying to start work, and the fix is somebody else's file. Checking the
     anchors here means CI finds it first.

This does NOT generate into the tree: writing five real registries during a test
would either dirty the checkout or need a full copy of it. It renders the
templates in memory and reads the anchors out of the real files -- which is
exactly the pair that can drift. The end-to-end proof (generate, run the gates,
lint the result) is in the ticket, with its output.

Run: python3 backend/scripts/test_widget_scaffold.py
"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TPL = os.path.join(ROOT, 'backend', 'scripts', 'widget_template')
GEN = os.path.join(ROOT, 'backend', 'scripts', 'edablo-widget')

ok = 0
fails = []


def check(cond, what):
    global ok
    if cond:
        ok += 1
    else:
        fails.append(what)


# T1656: the DoD-2 check below is the one shape an anti-emptiness THRESHOLD cannot
# help -- it passes precisely when the pattern finds nothing, so a pattern that has
# stopped matching anything is indistinguishable from a clean template. Measured
# 2026-09-12: prefixing this regex so it could never match left the harness at
# PASS 32/32. The other checks on `idx` prove the template was READ; only this
# proves the PATTERN still works, which is the half that went vacuous.
_LITERAL_EMPTY = re.compile(r'=\s*\[\]\s*[,}]')


def prove_literal_empty_pattern():
    check(bool(_LITERAL_EMPTY.search("const { rows = [], cols } = cfg;")),
          'the DoD-2 pattern still catches a literal [] default (positive control)')
    check(bool(_LITERAL_EMPTY.search("const { rows = [] } = cfg;")),
          'the DoD-2 pattern still catches a literal [] before a closing brace')
    check(not _LITERAL_EMPTY.search("const { rows = EMPTY_LIST, cols } = cfg;"),
          'the DoD-2 pattern still spares the stableEmpty form it exists to allow')


def render(name):
    with open(os.path.join(TPL, name), encoding='utf-8') as fh:
        s = fh.read()
    for k, v in (('Name', 'Sample'), ('key', 'sample'), ('TICKET', 'T1553')):
        s = s.replace('{{' + k + '}}', v)
    return s


check(os.path.exists(GEN), 'the generator exists')
for f in ('index.jsx.tmpl', 'Config.jsx.tmpl', 'Lazy.jsx.tmpl', 'model.js.tmpl', 'test_model.cjs.tmpl'):
    check(os.path.exists(os.path.join(TPL, f)), 'template %s exists' % f)

idx = render('index.jsx.tmpl')
cfg = render('Config.jsx.tmpl')
lazy = render('Lazy.jsx.tmpl')

# ── the mechanical DoD points, each named by its number so a failure says WHICH
check('EMPTY_LIST' in idx and 'EMPTY_OBJECT' in idx, 'DoD 2: stable defaults come from stableEmpty')
check(not _LITERAL_EMPTY.search(idx), 'DoD 2: no literal [] default in the destructuring (KL-698)')
check('usePrintState(' in idx and "kind: 'sample'" in idx, 'DoD 3: print state registered with a kind')
check('useOpenRecord' in idx and 'utils/openRecord' not in idx,
      'DoD 8: the record opens through the HOOK, not a bare dispatch (T1484)')
check('data-toolbar' in idx, 'DoD 12: the toolbar carries data-toolbar')
check('flex-wrap md:flex-nowrap' in idx, 'DoD 12: the toolbar wraps below md (T711/T1458)')
check("role={canOpen ? 'button' : undefined}" in idx and 'onKeyDown' in idx,
      'DoD 12/T1469: a row is reachable and operable without a mouse')
check('useSchemaThenRows' in idx and 'wantFieldIds' in idx, 'DoD 1: rows narrowed to the fields read')
check('userFilterFieldIds' in idx and 'colorFieldIds' in idx,
      'DoD 1: filter and colour fields are asked for too, or the rule never matches (KL-684)')
check('useWidgetUserFilters' in idx and 'WidgetUserFilterBar' in idx,
      'DoD 14: the user-filter block comes from the shared hook, not a sixth copy')
check("from '../../utils/cellText'" in idx, 'T1567: one cell projection, the one the table shows')
check('PanelPrimitives' in cfg, 'DoD 14: the config panel is built from the primitives')
check('help="sample.intro"' in cfg, 'DoD 15: the help id is anchored on a screen')
check('lazyWithReload' in lazy, 'T1448: the widget is behind a lazy boundary, not in the main chunk')

model_test = render('test_model.cjs.tmpl')
check('KL-626' in model_test, 'DoD 16: the generated test tells the author to prove it can go red')

# ── the anchors. This is the half that rots without anyone touching this ticket.
with open(GEN, encoding='utf-8') as fh:
    gen = fh.read()
ANCHORS = [
    ('frontend/src/widgets/registry.js', 'export const WIDGET_REGISTRY = {\n'),
    ('frontend/src/widgets/registry.js', '// To add a new widget: import it here and add an entry to WIDGET_REGISTRY\n'),
    ('frontend/src/components/widgetConfig/navConfig.jsx', 'const NAV_AVAILABLE = {\n'),
    ('frontend/src/help/registry.toolWidgets.js', 'export const TOOL_WIDGET_HELP = {\n'),
    ('backend/pdf_instruments.py', '_INSTRUMENTS = {\n'),
    ('docs/manual/en/README.md', '## Widgets\n\n'),
]
for rel, anchor in ANCHORS:
    p = os.path.join(ROOT, rel)
    if not os.path.exists(p):
        fails.append('%s exists (the generator writes into it)' % rel)
        continue
    with open(p, encoding='utf-8') as fh:
        body = fh.read()
    check(anchor in body, 'anchor still in %s: %r' % (rel, anchor.strip()[:46]))
    # ...and the generator still looks for exactly this string
    check(repr(anchor)[1:-1].replace('\\n', '\\\\n') in gen or anchor.strip()[:30] in gen,
          'the generator still names that anchor for %s' % rel)

check("'docs', 'manual', 'en', 'widgets', page + '.md'" in gen,
      'DoD 15: the generator writes the chapter the help entry links to')

prove_literal_empty_pattern()

print(('FAIL %d/%d' % (len(fails), ok + len(fails))) if fails else ('PASS %d/%d' % (ok, ok)))
for f in fails:
    print('  x ' + f)
sys.exit(1 if fails else 0)
