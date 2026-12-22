#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_pdf_sched_matrix_colors.py -- T1420: the printed
Scheduler and Matrix carry the colour rules the screen paints, and a linked view
of either type prints its CONTENT inside a record PDF.

Two traps, both of which look correct on paper:

(a) The publisher narrows the fetch to the columns the widget MAPS (label,
    start, end, resource / label, extra, row, col), while a colour rule may read
    any column at all. Narrowed away, the chip is simply absent from the printed
    row and every block prints plain -- no error, nothing to notice. So the
    fixture uses a rule field OUTSIDE the mapped set, and paints TWO DIFFERENT
    colours plus one uncoloured block: with one colour only, a painter that
    tints everything identically passes and proves nothing (T1363).

(b) scheduler / matrix are view types whose painter lives in the INSTRUMENT
    registry. The page path knows that (pdf_widget); the record path did not,
    read their state as a table, found no `columns` and printed "No visible
    columns" -- a true sentence about the wrong thing.

Run: python3 backend/scripts/test_pdf_sched_matrix_colors.py   (plain python, no server)
"""
import io
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from backend import pdf_instruments as PI                      # noqa: E402
from backend import pdf_record as PRec                         # noqa: E402
from backend.pdf_common import _REFLECT_COLORS                 # noqa: E402

# Colour on paper is opt-in: the PDF button's "reflect colors" toggle sets this
# contextvar and _build_row_paint answers None without it. A test that forgets
# it measures the toggle being off and reads it as a missing feature (T1413).
_REFLECT_COLORS.set(True)

fails = []


def check(name, ok, detail=''):
    if not ok:
        fails.append(name + (' — ' + detail if detail else ''))
    print(('PASS  ' if ok else 'FAIL  ') + name + (('  — ' + detail) if (detail and not ok) else ''))


# 100 = label, 101 = start, 102 = end. 900 is the rule's field and is deliberately
# NOT one of the columns either widget maps -- that is the whole point of (a).
LABEL, START, END, RULE_FIELD = '100', '101', '102', '900'
GREEN, RED = '#22c55e', '#ef4444'

CURRENT = {'tenant_id': 'northwind'}

# Three rows: two painted DIFFERENT colours, one with no chip at all. A painter
# that ignores the rules and one that tints every block the same both fail here;
# with a single colour in the fixture they would both pass.
ROWS = [
    {'kind': 'data', 'rowid': 1, 'val': {LABEL: 'Cutting'},
     'chips': {RULE_FIELD: [('Done', GREEN, '#ffffff')]}},
    {'kind': 'data', 'rowid': 2, 'val': {LABEL: 'Welding'},
     'chips': {RULE_FIELD: [('Overdue', RED, '#ffffff')]}},
    {'kind': 'data', 'rowid': 3, 'val': {LABEL: 'Packing'}, 'chips': {}},
]

RULES = {'background': [], 'leftBorder': [], 'backgroundField': RULE_FIELD,
         'leftBorderField': None}

SCHED_WIDGET = {'id': 'w_sched', 'type': 'scheduler', 'config': {}}
SCHED_STATE = {
    'kind': 'scheduler', 'tableId': 55,
    'fieldIds': [LABEL, START, END],
    'colorRules': RULES,
    'scopeRowIds': [1, 2, 3], 'rowOrder': [1, 2, 3],
    'scheduler': {
        'scale': 'day',
        'win': {'start': 1757052000000, 'end': 1757088000000},
        'lanes': [{'key': 'L1', 'label': 'Line 1', 'unassigned': False, 'depth': 1}],
        'blocks': [{'rowid': 1, 'key': 'L1', 'start': 1757055600000, 'end': 1757059200000, 'lane': 0},
                   {'rowid': 2, 'key': 'L1', 'start': 1757062800000, 'end': 1757066400000, 'lane': 0},
                   {'rowid': 3, 'key': 'L1', 'start': 1757070000000, 'end': 1757073600000, 'lane': 0}],
    },
}

MATRIX_WIDGET = {'id': 'w_mx', 'type': 'matrix', 'config': {}}
MATRIX_STATE = {
    'kind': 'matrix', 'tableId': 55,
    'fieldIds': [LABEL, START],
    'colorRules': RULES,
    'scopeRowIds': [1, 2, 3], 'rowOrder': [1, 2, 3],
    'matrix': {
        'rows': [{'key': 'R1', 'label': 'Todo', 'none': False}],
        'cols': [{'key': 'C1', 'label': 'Alice', 'none': False}],
        'cells': [{'rowid': 1, 'row': 'R1', 'col': 'C1'},
                  {'rowid': 2, 'row': 'R1', 'col': 'C1'},
                  {'rowid': 3, 'row': 'R1', 'col': 'C1'}],
    },
}


def render(painter, widget, state, rows=ROWS, reflect=True):
    """Drive the real painter with the row shape _view_rows produces."""
    orig_rows, orig_paint = PI._view_rows, PI._build_row_paint
    PI._view_rows = lambda st, cur, pid, wid: (rows, False)
    if not reflect:
        PI._build_row_paint = lambda *a, **k: None       # colour reflection off
    try:
        return painter(widget, state, CURRENT, 'pg_x')
    finally:
        PI._view_rows, PI._build_row_paint = orig_rows, orig_paint


for label, painter, widget, state, box in (
        ('scheduler', PI._render_scheduler, SCHED_WIDGET, SCHED_STATE, 'sd-blk'),
        ('matrix', PI._render_matrix, MATRIX_WIDGET, MATRIX_STATE, 'mx-card')):

    html = render(painter, widget, state)

    # 1. THE assertion: the rule's field is outside the mapped columns, and the
    #    blocks are still painted. Fails the moment the publisher's narrowing
    #    drops the rule's own column.
    check('%s: a rule on an UNMAPPED field still paints' % label,
          'background:' in html, 'no background style in the output at all')

    # 2. Two colours, not one. A painter that tints every block the same passes
    #    assertion 1 and is just as wrong (T1363: the fixture has to be able to
    #    tell a correct painter from a uniform one).
    check('%s: the two rules paint DIFFERENT colours' % label,
          ('background:%s' % GREEN) in html and ('background:%s' % RED) in html,
          'green=%s red=%s' % (('background:%s' % GREEN) in html, ('background:%s' % RED) in html))

    # 3. The row with no chip stays unpainted -- the control for "tints everything".
    check('%s: exactly the two chipped rows are styled' % label,
          html.count('style="background:') == 2,
          '%d styled of 3 rows' % html.count('style="background:'))
    check('%s: the unpainted block still prints its label' % label, 'Packing' in html)

    # 4. Colour reflection off (the PDF button's own toggle): no colour, and the
    #    painter copes with paint=None rather than crashing.
    plain = render(painter, widget, state, reflect=False)
    check('%s: reflection off -> no styles' % label, 'style="background' not in plain)
    check('%s: ...but the blocks still print' % label,
          'Cutting' in plain and 'Welding' in plain and 'Packing' in plain)

    # 5. No rules configured at all: unchanged output, no crash.
    bare = dict(state)
    bare['colorRules'] = None
    out = render(painter, widget, bare)
    check('%s: no rules configured -> still renders' % label, 'Cutting' in out)
    check('%s: ...and prints no colour' % label, 'style="background' not in out)

    # 6. The box the reader recognises is still the one being painted.
    check('%s: the paint lands on the %s box' % (label, box), box in html)


# ── (b) the record path ──────────────────────────────────────────────────────
# A linked view whose ACTIVE view is a scheduler/matrix publishes an instrument
# state. Before T1420 the record path handed it to _render_view, which read it as
# a table, found no `columns`, and printed "No visible columns".
for label, wid, state, wanted in (('scheduler', 'w_sched', SCHED_STATE, 'Line 1'),
                                  ('matrix', 'w_mx', MATRIX_STATE, 'Todo')):
    linked = {'id': wid, 'type': 'linked', 'config': {'envelope': {      # T2493: its own table and view
        'shared': {'tableId': state.get('tableId')}, 'views': [{'viewId': 'v', 'type': label}]}}}
    ctx = PRec._RecordCtx(55, 7, {}, {}, {wid: state}, CURRENT)
    orig = PI._view_rows
    PI._view_rows = lambda st, cur, pid, w: (ROWS, False)
    try:
        html = PRec._render_record_widget(linked, ctx, 'pg_x')
    finally:
        PI._view_rows = orig
    check('record PDF: a linked %s does NOT say "No visible columns"' % label,
          'No visible columns' not in html, html[:120])
    check('record PDF: a linked %s prints its content' % label, wanted in html, html[:120])
    check('record PDF: a linked %s keeps its colours' % label, 'background:%s' % GREEN in html)

# ── the publisher half ───────────────────────────────────────────────────────
# Everything above drives the PAINTER with a state handed to it directly, so it
# proves the server half and NOTHING about the browser half. If the widget stops
# putting `colorRules` in its print state, or stops widening `fieldIds` to the
# rules' own columns, every assertion above still passes and paper still prints
# plain -- the T1413 trap, one widget over. Reading the source is a weak proof
# and is meant as a REGRESSION latch, not as the acceptance evidence: that is the
# measured DOM-vs-PDF comparison in the ticket's Verify steps.
_SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                    'frontend', 'src', 'widgets')
for wname in ('Scheduler', 'Matrix'):
    src = io.open(os.path.join(_SRC, wname, 'index.jsx'), encoding='utf-8').read()
    body = src.split('usePrintState(')[1] if 'usePrintState(' in src else ''
    check('%s publishes colorRules in its print state' % wname,
          'colorRules: printableColorRules(colorRules)' in body)
    check('%s widens the printed fieldIds to the rules\' columns' % wname,
          'colorFieldIds' in body.split('scopeRowIds')[0])

print()
if fails:
    print('FAIL: %d problem(s)' % len(fails))
    for f in fails:
        print('  - ' + f)
    sys.exit(1)
print('PASS: scheduler and matrix print the colours the screen paints, in pages and in records')
