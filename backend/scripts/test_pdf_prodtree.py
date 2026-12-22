#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_pdf_prodtree.py -- T2243: the production tree's paper painter.
Painted from the print state alone; this pins the contract the widget publishes
(prodtree.groups[].chips[]) and that nothing from the client reaches the HTML raw."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from backend.pdf_prodtree import render_prodtree   # noqa: E402

passed = failed = 0


def ok(label, cond, got=None):
    global passed, failed
    if cond:
        passed += 1
    else:
        failed += 1
    print(('PASS  ' if cond else 'FAIL  ') + label + ('' if cond else '   got: %r' % (got,)))


state = {'kind': 'view', 'viewType': 'prodtree', 'prodtree': {
    'summary': {'ready': 1, 'done': 2, 'nodes': 5},
    'groups': [
        {'depth': 0, 'label': 'Machine <b>', 'more': 0, 'chips': [{'label': 'Składanie', 'color': '#22c55e', 'done': 0, 'total': 1, 'status': 'waiting'}]},
        {'depth': 1, 'label': 'Frame', 'more': 3, 'chips': [
            {'label': 'Spawanie', 'color': '#3b82f6', 'done': 1, 'total': 1, 'status': 'done'},
            {'label': 'Frezowanie', 'color': 'javascript:alert(1)', 'done': 0, 'total': 1, 'status': 'ready'},
            {'label': 'X', 'color': '#000000', 'done': 'abc', 'total': 2, 'status': 'nonsense'}]},
    ]}}
html = render_prodtree(state)
ok('summary line', '1 can start now · 2 of 5 steps done' in html, html[:200])
ok('labels are escaped', 'Machine &lt;b&gt;' in html and '<b>Machine' not in html)
ok('counts as done/total', '<b>1/1</b>' in html and '<b>0/1</b>' in html)
ok('the step that can start is framed (dashed)', 'dashed' in html)
ok('a colour that is not a hex never reaches the style', 'javascript' not in html)
ok('a non-numeric count prints as 0', '<b>0/2</b>' in html)
ok('an unknown status falls back to waiting', html.count('dashed') == 1)
ok('collapsed branch says how much is inside', '+3' in html)
ok('depth indents', 'padding:2px 0 2px 14px' in html)
ok('no snapshot -> a placeholder, not an empty box', 'nothing to print' in render_prodtree({}))
# T2250 round 4: the operation marker on paper.
FLAME = [['path', {'d': 'M12 3q1 4 4 6.5t3 5.5a1 1 0 0 1-14 0'}]]
def chip_html(c):
    return render_prodtree({'prodtree': {'groups': [{'depth': 0, 'label': 'A', 'chips': [dict({'label': 'Spawanie', 'done': 0, 'total': 1, 'status': 'waiting'}, **c)]}]}})
h = chip_html({'marker': 'icon', 'icon': FLAME, 'color': '#ff0000'})
ok('R4 icon: the icon is drawn in grey, no colour stripe', '<svg' in h and 'stroke="#4b5563"' in h and '#ff0000' not in h, h)
h = chip_html({'marker': 'iconColor', 'icon': FLAME, 'color': '#ff0000'})
ok('R4 icon in colour: stroke = the operation colour', 'stroke="#ff0000"' in h and 'width:4px' not in h, h)
h = chip_html({'marker': 'color', 'icon': FLAME, 'color': '#ff0000'})
ok('R4 colour: the stripe, no icon', 'background:#ff0000' in h and '<svg' not in h, h)
h = chip_html({'color': '#ff0000'})
ok('R4 a snapshot from before round 4 (no marker) keeps the stripe', 'background:#ff0000' in h and '<svg' not in h, h)
h = chip_html({'marker': 'icon', 'icon': [['script', {}], ['path', {'d': 'M1 1', 'onload': 'x', 'style': 'a'}], ['circle', {'r': '3"><script>'}]], 'color': '#ff0000'})
ok('R4 only whitelisted tags / attributes / plain values reach the svg', 'script' not in h and 'onload' not in h and 'style="a"' not in h and '<path d="M1 1"/>' in h and '<circle/>' in h, h)
h = chip_html({'marker': 'icon', 'icon': '<svg onload=1>', 'color': '#ff0000'})
ok('R4 markup instead of data draws nothing (no stripe either)', '<svg' not in h and 'onload' not in h and 'width:4px' not in h, h)
print('\n%d passed, %d failed' % (passed, failed))
sys.exit(1 if failed else 0)
