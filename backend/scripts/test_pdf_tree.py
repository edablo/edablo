#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_pdf_tree.py -- T1395: the printed tree is the WALK the screen
showed. Pure python: rows arrive already in rowOrder (as _view_rows hands them
back), the print state is literal, paint is a stub. Self-skips when the import
chain is unavailable (CI without backend deps).
    python3 backend/scripts/test_pdf_tree.py
"""
import os, re, sys
_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
from backend.scripts.skip_policy import skip_import  # noqa: E402
try:
    from backend.pdf_views import _render_tree
except Exception as e:   # noqa: BLE001 -- a missing dependency is a skip, not a failure
    skip_import("test_pdf_tree", e)

passed = failed = 0
def ok(label, cond, extra=''):
    global passed, failed
    passed += bool(cond); failed += (not cond)
    print(("PASS" if cond else "FAIL") + "  " + label + (("  => " + str(extra)) if (extra and not cond) else ""))

R = lambda rid, nr, qty: {'kind': 'data', 'rowid': rid, 'val': {'f_nr': nr, 'f_q': qty}, 'chips': {}}
# rowOrder already applied by _view_rows: root, child A (path), grandchild (hit), child B (hit)
rows = [R(1, 'B03-00', 1), R(2, 'B03-01', 1), R(3, 'B03-01.1', 8), R(4, 'B03-02', 16)]
card = {'slot1FieldId': 'f_nr', 'slot2Fields': [{'fieldId': 'f_q'}], 'photoSide': 'left'}
meta = {'1': {'depth': 0, 'path': True}, '2': {'depth': 1, 'path': True}, '3': {'depth': 2, 'path': False}, '4': {'depth': 1, 'path': False}}
labels = {'f_q': 'Ilosc'}
painted = []
paint = lambda rid, chips: (painted.append(rid) or ('#fee2e2', '#111827', None))   # (bg, fg, bd) -- _paint_css's tuple

html = _render_tree(rows, {'rowHeight': 2, 'rows': meta, 'labels': labels}, card, {}, paint=paint)

# 1. order preserved, one card per row
seq = re.findall(r'B03-\d\d(?:\.\d)?', html)
ok('order is the rowOrder the client published', seq == ['B03-00', 'B03-01', 'B03-01.1', 'B03-02'], seq)
# 2. indentation from depth, 14px per level
margins = re.findall(r'margin-left:(\d+)px', html)
ok('depth -> indentation (0,14,28,14)', margins == ['0', '14', '28', '14'], margins)
# 3. path rows muted and marked; hits not
blocks = re.findall(r'<div class="tr-row([^"]*)" style="[^"]*"([^>]*)>', html)
ok('two path rows carry tr-path + data-tree-path, two hits carry neither',
   [(' tr-path' in c, 'data-tree-path' in a) for c, a in blocks] == [(True, True), (True, True), (False, False), (False, False)], blocks)
# 4. paint is asked ONLY for hits -- a path row gets no rule colour (T1394 mirrored)
ok('paint consulted for hits only (rowids 3,4)', sorted(painted) == [3, 4], painted)
# 5. labels at 3 lines, resolved from tree.labels (paper has no title fallback)
ok('labels shown at rowHeight 2 (from tree.labels)', html.count('<span class="cd-lb">Ilosc</span>') == 4, html.count('cd-lb'))
# 6. one line: no labels, compact card
h0 = _render_tree(rows, {'rowHeight': 0, 'rows': meta, 'labels': labels}, card, {}, paint=None)
ok('rowHeight 0 -> no labels', 'cd-lb' not in h0)
ok('rowHeight 0 -> compact cards', h0.count(' cd-c') == 4, h0.count(' cd-c'))
# 7. a row absent from the meta map is still printed, at depth 0, as a hit
h1 = _render_tree(rows, {'rowHeight': 2, 'rows': {}, 'labels': {}}, card, {}, paint=None)
ok('rows with no meta print at depth 0, unmuted', 'tr-path' not in h1 and h1.count('margin-left:0px') == 4)
# 8. EMPTY kept set -> no records, never the whole table (scope [] semantics end here)
ok('no rows -> placeholder', 'No records' in _render_tree([], {'rowHeight': 2, 'rows': meta}, card, {}, None))
# 9. a group row (never produced for a tree, but _view_rows can) is skipped, not crashed
h2 = _render_tree([{'kind': 'group', 'rowid': None, 'label': 'x'}] + rows[:1], {'rowHeight': 2, 'rows': meta}, card, {}, None)
ok('group rows are skipped', h2.count('tr-row') == 1)

print("test_pdf_tree.py: %d passed, %d failed" % (passed, failed))
sys.exit(1 if failed else 0)
