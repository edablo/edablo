#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_print_parity_gate.py -- T1550: the parity gate can go RED,
and goes red for the right reason.

A gate nobody ever forced to fail is not evidence of anything (KL-704, KL-660):
the first version of the T1513 hook check was green while the bug it was written
for was live. So every claim check_print_parity.py makes is exercised here by
BREAKING a copy of the real tree and demanding the specific message back --
including the two ways it must refuse to answer at all (bad --root, rotted
pattern), because a gate that says OK about files it never read is the failure
mode that matters most.

The fixtures are copies of the REAL registries, not miniatures of them: a
hand-written stub would stop resembling the tree the moment either side moved.

Run: python3 backend/scripts/test_print_parity_gate.py   (plain python, no server)
"""
import os
import re
import shutil
from gate_fixture import copy_gate   # T1675
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
GATE = os.path.join('backend', 'scripts', 'check_print_parity.py')
FILES = [
    'frontend/src/widgets/viewRenderers.js',
    'frontend/src/widgets/registry.js',
    'backend/recordlayout_schema.py',
    'backend/pdf_instruments.py',
    'backend/pdf_widget.py',
    'backend/pdf_render.py',
    'backend/pdf_record.py',
    'backend/scripts/check_print_parity.py',
    'backend/scripts/print_parity_baseline.txt',
]

fails = []


def check(name, ok, detail=''):
    if not ok:
        fails.append(name + (' — ' + detail if detail else ''))
    print(('PASS  ' if ok else 'FAIL  ') + name + (('  — ' + detail) if (detail and not ok) else ''))


def make_tree():
    d = tempfile.mkdtemp(prefix='t1550_')
    for rel in FILES:
        dst = os.path.join(d, rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy2(os.path.join(ROOT, rel), dst)
    # T1675: FILES names the gate, but a list cannot name what the gate IMPORTS --
    # it would have to be edited on the day that changes, by someone with no reason
    # to look here. copy_gate re-copies the gate (harmless) and adds its transitive
    # backend/scripts imports. Nothing today; the trap tomorrow.
    copy_gate(ROOT, d, GATE)
    return d


def run(root, extra=None):
    p = subprocess.run([sys.executable, os.path.join(root, GATE), '--root', root] + (extra or []),
                       capture_output=True, text=True)
    return p.returncode, p.stdout + p.stderr


def seed_gap(root, name='barcode'):
    """Give the throwaway tree a type with no painter AND the baseline line that
    excuses it -- so the baseline assertions below test the RULE instead of
    whatever the real tree happens to be missing today.

    They used to assert on `record:signature`, the one real gap that existed when
    this file was written. T1440 then supplied that painter and correctly deleted
    the baseline line, and these two checks went red on dev for six commits --
    blocking every session, over a fix working exactly as designed. A guard that
    measures the state of the world instead of its own rule fails when the world
    is REPAIRED, which is the worst possible moment to be shouting.

    The sharpest way to say it: the old assertion would have passed FOREVER as
    long as nobody ever fixed that gap. It rewarded the bug for existing.
    """
    # ⚠ ANCHORED ON THE SET'S CLOSING BRACE, not on whichever type happens to be
    # last. The first version cut at '"signature"}' and broke the day a type was
    # added after it (T1531) -- the fixture stopped applying and this file failed
    # with "fixture anchor missing", which reads like the GATE is broken rather
    # than like the probe missing its target. Same family as the harnesses T1655
    # repaired: an anchor aimed at today's text, not at the thing it means.
    src = open(os.path.join(root, 'backend/recordlayout_schema.py'), encoding='utf-8').read()
    m = re.search(r'RECORD_WIDGET_TYPES\s*=\s*\{.*?\}', src, re.S)
    assert m, 'RECORD_WIDGET_TYPES not found in backend/recordlayout_schema.py'
    edit(root, 'backend/recordlayout_schema.py', m.group(0), m.group(0)[:-1] + ', "%s"}' % name)
    with open(os.path.join(root, 'backend/scripts/print_parity_baseline.txt'), 'a', encoding='utf-8') as fh:
        fh.write('\nrecord:%s   # seeded by test_print_parity_gate.py\n' % name)
    return 'record:' + name


def set_kinds(root, shape):
    """SET the shape of _INSTRUMENT_VIEW_KINDS in the throwaway tree, instead of
    rewriting whichever shape production happens to hold.

    The first version of these two cases did `edit(..., "frozenset({'scheduler',
    'matrix'})", 'frozenset(_INSTRUMENTS)')` -- it MADE the derived form by
    replacing the literal, so it silently assumed production still held the
    literal. The moment the change this gate had just green-lit landed, the
    fixture's anchor stopped existing and the test died on its own scaffolding.
    Written while fixing exactly this class of bug, hours after it took CI down.
    A fixture that assumes the state of the world ages the day the world moves;
    one that SETS what it needs does not.
    """
    p = os.path.join(root, 'backend/pdf_widget.py')
    with open(p, encoding='utf-8') as fh:
        src = fh.read()
    out, n = re.subn(r'_INSTRUMENT_VIEW_KINDS\s*=\s*[^\n]+', '_INSTRUMENT_VIEW_KINDS = ' + shape, src, count=1)
    assert n == 1, 'no _INSTRUMENT_VIEW_KINDS assignment found in pdf_widget.py'
    with open(p, 'w', encoding='utf-8') as fh:
        fh.write(out)


def edit(root, rel, old, new):
    p = os.path.join(root, rel)
    with open(p, encoding='utf-8') as fh:
        s = fh.read()
    assert s.count(old) >= 1, 'fixture anchor missing in %s: %r' % (rel, old[:60])
    with open(p, 'w', encoding='utf-8') as fh:
        fh.write(s.replace(old, new, 1))


trees = []
try:
    # 0. The tree as committed passes -- the baseline covers the one known gap.
    t = make_tree(); trees.append(t)
    rc, out = run(t)
    check('the real tree passes', rc == 0, out.strip()[:200])
    check('...and says how many types it compared', 'type(s) compared across' in out, out.strip()[:120])

    # 0b. A baselined gap is TOLERATED and NAMED -- the gap is seeded here, not
    #     borrowed from the real tree, so this keeps testing the rule after the
    #     last real gap is fixed.
    t = make_tree(); trees.append(t)
    key = seed_gap(t)
    rc, out = run(t)
    check('a baselined gap passes instead of blocking everyone', rc == 0, out.strip()[:200])
    check('...and the gate NAMES it rather than hiding it', key in out, out.strip()[:200])

    # 1. THE ticket's step 1: a view type with no painter is named.
    t = make_tree(); trees.append(t)
    edit(t, 'frontend/src/widgets/viewRenderers.js', '  table: lazyPart(', '  sunburst: RecordDetailView,\n  table: lazyPart(')
    rc, out = run(t)
    check('a NEW view type without a painter fails the gate', rc == 1, 'exit=%d' % rc)
    check('...and the failure names the type', "'sunburst'" in out, out.strip()[:200])
    check('...and names where to add the painter', '_render_view' in out, out.strip()[:200])

    # 2. The ticket's step 2: give it a painter -> green. Same tree, one line added.
    # T1481: the view arms moved to pdf_widget with _render_view itself. The fixture
    # follows the code -- that is the point of editing a real tree rather than a mock.
    edit(t, 'backend/pdf_widget.py', "    if vt == 'calendar':", "    if vt == 'sunburst': return _render_table(w, state, current, page_id)\n    if vt == 'calendar':")
    rc, out = run(t)
    check('...and adding the painter turns it green again', rc == 0, out.strip()[:200])

    # 3. Same for a record widget type -- the surface the live gap is on.
    t = make_tree(); trees.append(t)
    _src = open(os.path.join(t, 'backend/recordlayout_schema.py'), encoding='utf-8').read()
    _m = re.search(r'RECORD_WIDGET_TYPES\s*=\s*\{.*?\}', _src, re.S)
    assert _m, 'RECORD_WIDGET_TYPES not found'
    edit(t, 'backend/recordlayout_schema.py', _m.group(0), _m.group(0)[:-1] + ', "barcode"}')
    rc, out = run(t)
    check('a NEW record widget type without a painter fails', rc == 1 and "'barcode'" in out, out.strip()[:200])

    # 4. And for a page widget type.
    t = make_tree(); trees.append(t)
    edit(t, 'frontend/src/widgets/registry.js', 'export const WIDGET_REGISTRY = {', 'export const WIDGET_REGISTRY = {\n  sparkline: { label: \'Sparkline\' },')
    rc, out = run(t)
    check('a NEW page widget type without a painter fails', rc == 1 and "'sparkline'" in out, out.strip()[:200])

    # 5. The reverse direction: a painter whose type left the front is dead code
    #    that looks like coverage.
    t = make_tree(); trees.append(t)
    edit(t, 'frontend/src/widgets/registry.js', '  alerts: {', '  alerts_renamed: {')
    rc, out = run(t)
    check('a painter with no matching front-end type is reported as dead',
          rc == 1 and 'dead painter' in out, out.strip()[:220])

    # 6. Removing an existing painter arm is caught -- the regression this gate is
    #    actually for, as opposed to a type being ADDED.
    t = make_tree(); trees.append(t)
    edit(t, 'backend/pdf_widget.py', "    if vt == 'tree':", "    if vt == 'tree_disabled':")   # T1481
    rc, out = run(t)
    check('REMOVING a painter arm fails the gate', rc == 1 and "'tree'" in out, out.strip()[:200])

    # 7. The baseline shrinks only: an entry that is no longer a gap is an error,
    #    so the ticket that fixes it must delete its line. Seeded gap again, then
    #    given a painter -- the exact sequence T1440 went through for real.
    t = make_tree(); trees.append(t)
    seed_gap(t)
    edit(t, 'backend/pdf_record.py', "    if wtype == 'buttons':", "    if wtype == 'barcode':\n        return ''\n    if wtype == 'buttons':")
    rc, out = run(t)
    check('a baseline entry that is no longer a gap fails (shrink-only)',
          rc == 1 and 'NO LONGER a gap' in out, out.strip()[:220])

    # 8. An unneeded EXCUSED entry is reported -- it would silently excuse the type
    #    if the arm covering it were ever removed.
    t = make_tree(); trees.append(t)
    edit(t, 'backend/scripts/check_print_parity.py', "EXCUSED = {", "EXCUSED = {\n    ('record', 'stat'): 'not actually missing',")
    rc, out = run(t)
    check('an EXCUSED entry a painter already covers is reported',
          rc == 1 and 'unneeded exception' in out, out.strip()[:220])

    # 9. Refusing to answer beats answering wrongly: a relative root would resolve
    #    against the CALLER's cwd and check a different tree (KL-704/KL-701).
    t = make_tree(); trees.append(t)
    p = subprocess.run([sys.executable, os.path.join(t, GATE), '--root', 'backend'],
                       capture_output=True, text=True, cwd=t)
    check('a RELATIVE --root is refused, not silently resolved',
          p.returncode == 2 and 'must be ABSOLUTE' in (p.stdout + p.stderr),
          (p.stdout + p.stderr).strip()[:200])
    p = subprocess.run([sys.executable, os.path.join(t, GATE)], capture_output=True, text=True)
    check('--root is required at all', p.returncode != 0, 'exit=%d' % p.returncode)

    # 10. Pattern rot: if a registry is renamed, the gate must SAY SO, never report
    #     OK on a list it could not find. This is the "green zero" failure.
    t = make_tree(); trees.append(t)
    edit(t, 'frontend/src/widgets/viewRenderers.js', 'export const VIEW_RENDERERS = {', 'export const VIEW_RENDERERS_V2 = {')
    rc, out = run(t)
    check('a renamed registry makes the gate REFUSE, not report OK',
          rc == 2 and 'found NO view types' in out, 'exit=%d %s' % (rc, out.strip()[:180]))

    # 10b. T1444: _INSTRUMENT_VIEW_KINDS may be DERIVED from the registry instead
    #      of hand-written, and the gate must read that shape too -- otherwise the
    #      gate would be forcing the code to stay hand-maintained so that the gate
    #      can keep parsing it, which has the relationship backwards.
    t = make_tree(); trees.append(t)
    set_kinds(t, 'frozenset(_INSTRUMENTS)')
    rc, out = run(t)
    check('the DERIVED _INSTRUMENT_VIEW_KINDS is understood', rc == 0, out.strip()[:200])
    #      ...and still provides the coverage the literal did: delete the scheduler
    #      painter and the gate must notice, exactly as with the literal form.
    edit(t, 'backend/pdf_instruments.py', "    'scheduler': _Instrument(_render_scheduler", "    'scheduler_off': _Instrument(_render_scheduler")
    rc, out = run(t)
    check('...and a view type it covered is still checked through it',
          rc == 1 and "'scheduler'" in out, 'rc=%d %s' % (rc, out.strip()[:200]))

    # 10c. A shape it does NOT read is a refusal that names the contract -- not an
    #      AttributeError about a NoneType, which reads like the gate being broken.
    t = make_tree(); trees.append(t)
    set_kinds(t, 'INSTRUMENT_KINDS_FROM_SOMEWHERE_ELSE')
    rc, out = run(t)
    check('an unknown _INSTRUMENT_VIEW_KINDS shape refuses AND names the contract',
          rc == 2 and '_INSTRUMENT_VIEW_KINDS' in out and 'does not read' in out,
          'rc=%d %s' % (rc, out.strip()[:220]))

    # 10d. And the LITERAL shape is set explicitly too, so neither case depends on
    #      which spelling the repo carries today -- the point of set_kinds().
    t = make_tree(); trees.append(t)
    set_kinds(t, "frozenset({'scheduler', 'matrix'})")
    rc, out = run(t)
    check('the LITERAL _INSTRUMENT_VIEW_KINDS is understood', rc == 0, out.strip()[:200])

    # 11. Same for a renamed dispatch function on the backend side.
    t = make_tree(); trees.append(t)
    edit(t, 'backend/pdf_record.py', 'def _render_record_widget(', 'def _render_record_widget_v2(')
    rc, out = run(t)
    check('a renamed dispatch function makes the gate REFUSE',
          rc == 2 and 'refusing to report OK' in out, 'exit=%d %s' % (rc, out.strip()[:180]))
finally:
    for t in trees:
        shutil.rmtree(t, ignore_errors=True)

print()
if fails:
    print('FAIL: %d problem(s)' % len(fails))
    for f in fails:
        print('  - ' + f)
    sys.exit(1)
print('PASS: the parity gate goes red for every class it claims to catch')
