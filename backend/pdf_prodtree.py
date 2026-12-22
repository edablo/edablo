# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/pdf_prodtree.py  (T2243)
# The production tree on paper: the OUTLINE of what the screen shows -- one line per
# assembly (indented by depth), its operations as "name done/total" chips, the step
# that can start now framed.
#
# Painted from the widget's print state alone (state['prodtree']), with no second
# query: the tree is folded in the browser by prodTreeModel.js from rows the viewer
# already received through the gated /data path, and only COUNTS and labels travel
# here. That is also why there is no synth (pdf_record_synth): without a snapshot
# there is nothing to paint, and the placeholder says so.

import re

from .pdf_common import _esc, _placeholder

_STATUS_STYLE = {
    'done': 'color:#9ca3af;border:1px solid #e5e7eb;',
    'progress': 'color:#4b5563;border:1px solid #e5e7eb;',   # round 7: no "in progress" look -- plain, like waiting
    'ready': 'color:#111827;border:1.5px dashed #374151;background:#f3f4f6;',   # paper has no tenant accent: a dark dashed frame
    'waiting': 'color:#4b5563;border:1px solid #e5e7eb;',
}
_MAX_GROUPS = 2000   # a ceiling on what one widget may put on paper


def _hex(v):
    s = str(v or '')
    return s if len(s) == 7 and s[0] == '#' and all(c in '0123456789abcdefABCDEF' for c in s[1:]) else '#9ca3af'


# T2250 round 4: an operation's icon arrives as DATA -- [[tag, {attr: value}], ...], the
# children of the lucide <svg> the browser drew (frontend IconPicker/iconNode.js) -- and is
# rebuilt here from a whitelist, so no markup from the browser reaches the PDF renderer.
_ICON_TAGS = {'path', 'circle', 'rect', 'line', 'polyline', 'polygon', 'ellipse'}
_ICON_ATTRS = {'d', 'cx', 'cy', 'r', 'rx', 'ry', 'x', 'y', 'width', 'height', 'x1', 'y1', 'x2', 'y2', 'points'}
_ICON_VALUE = re.compile(r'^[0-9A-Za-z .,\-]{0,4000}$')
_ICON_MAX_PARTS = 40


def _icon_svg(node, color):
    if not isinstance(node, list) or not node:
        return ''
    parts = []
    for el in node[:_ICON_MAX_PARTS]:
        if not (isinstance(el, list) and len(el) == 2 and el[0] in _ICON_TAGS and isinstance(el[1], dict)):
            continue
        attrs = ''.join(' %s="%s"' % (k, v) for k, v in el[1].items()
                        if k in _ICON_ATTRS and isinstance(v, str) and _ICON_VALUE.match(v))
        parts.append('<%s%s/>' % (el[0], attrs))
    if not parts:
        return ''
    return ('<svg xmlns="http://www.w3.org/2000/svg" width="9" height="9" viewBox="0 0 24 24" fill="none" '
            'stroke="%s" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" '
            'style="vertical-align:-1px;margin-right:3px">%s</svg>' % (color, ''.join(parts)))


def _mark(c):
    marker = c.get('marker')
    if marker in ('icon', 'iconColor'):
        svg = _icon_svg(c.get('icon'), _hex(c.get('color')) if marker == 'iconColor' else '#4b5563')
        if svg:
            return svg
    if marker == 'icon':   # no drawing came with it: nothing rather than a colour the setup switched off
        return ''
    return ('<span style="display:inline-block;width:4px;height:9px;margin-right:3px;border-radius:1px;'
            'background:%s"></span>' % _hex(c.get('color')))


def _int(v):
    try:
        return max(0, int(v))
    except (TypeError, ValueError):
        return 0


def _chip(c):
    st = c.get('status') if c.get('status') in _STATUS_STYLE else 'waiting'
    return ('<span style="display:inline-block;margin:0 3px 2px 0;padding:1px 5px 1px 3px;border-radius:4px;'
            'font-size:8pt;white-space:nowrap;%s">%s%s <b>%d/%d</b></span>'
            % (_STATUS_STYLE[st], _mark(c), _esc(str(c.get('label') or '')), _int(c.get('done')), _int(c.get('total'))))


def render_prodtree(state):
    pt = state.get('prodtree') if isinstance(state.get('prodtree'), dict) else {}
    groups = [g for g in (pt.get('groups') or []) if isinstance(g, dict)][:_MAX_GROUPS]
    if not groups:
        return _placeholder('Production tree — nothing to print (open the page and print from there)')
    summary = pt.get('summary') if isinstance(pt.get('summary'), dict) else {}
    out = ['<div style="font-size:8pt;color:#4b5563;margin-bottom:4px">%d can start now · %d of %d steps done</div>'
           % (_int(summary.get('ready')), _int(summary.get('done')), _int(summary.get('nodes')))]
    for g in groups:
        chips = ''.join(_chip(c) for c in (g.get('chips') or []) if isinstance(c, dict))
        more = _int(g.get('more'))
        out.append('<div style="padding:2px 0 2px %dpx;border-bottom:1px solid #e5e7eb;page-break-inside:avoid">'
                   '<span style="display:inline-block;min-width:150px;font-size:9pt;font-weight:600">%s%s</span> %s</div>'
                   % (min(_int(g.get('depth')), 12) * 14, _esc(str(g.get('label') or '')),
                      (' <span style="font-weight:400;color:#9ca3af">+%d</span>' % more) if more else '', chips))
    return '<div class="prodtree">%s</div>' % ''.join(out)
