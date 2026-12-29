# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/pdf_pivot.py
# T1355: the pivot painter, lifted out of the pdf_render hub.
#
# WHY, and it is not tidiness: pdf_render.py sits exactly on its size cap, so any
# change that adds a line to it is blocked -- the cost of a file at its limit
# lands on whoever grows it next (INSTRUKCJA: "przekroczenie zatrzymuje sie u
# autora, nie u nastepnego"). Raising the number by hand is walking around the
# gate, and deleting explanatory comments to fit makes the code worse and the
# number meaningless. So: a seam.
#
# The seam is measured, not chosen. AST over the function: 56 lines, two callers,
# and ZERO dependencies on functions defined in pdf_render itself -- the same
# property that made _render_stat lift cleanly in T1354, and the one that
# separates a move from a refactor.
#
# The hub re-exports the name (`# noqa: F401`), so nothing that calls
# pdf_render._render_pivot needs to know it moved.
"""The pivot-view painter for the PDF renderer."""
from .observability.swallow import swallowed
from .pdf_common import _PRINT_DRAFT, _PRINT_LOCALE, _esc, _placeholder, widget_id_of


def _render_pivot(w, state, current, page_id):
    """T1031 S12: the pivot matrix through the SHARED renderer. The state is the
    very aggregate body the widget sends on screen (printRegistry, the Chart
    idiom); it is re-run server-side under the caller's real role, so a pivot
    inside a page print and the widget's own PDF button are ONE paint -- the
    T839 rule that retired the second ReportLab look for tables applies here
    from day one. Markup is self-contained (inline styles), independent of the
    table renderer's column machinery which has no meaning for a matrix."""
    body = dict(state.get('body') or {})
    table_id = state.get('tableId')      # T2493: bind_state put the widget's own table here
    if not body or table_id is None:
        return _placeholder('Pivot state unavailable')
    body['pageId'], body['widgetId'] = page_id, widget_id_of(w)   # T2493 (R2-65): never the browser's word
    body['draft'] = _PRINT_DRAFT.get()
    from .router_pivot import narrow, _pivot_aggregate, _pivot_fmt_num, _pivot_group_rows, _pivot_at
    import json as _json
    try:
        # T1111: the CORE, not the endpoint -- there is no Request in a print.
        resp = narrow(current, body, _pivot_aggregate(str(table_id), body, current, _PRINT_LOCALE.get()))
        data = _json.loads(bytes(resp.body).decode('utf-8'))
    except Exception:      # T2493 (R2-71): the reason goes to the log, not onto the sheet
        return swallowed('pdf_render._render_pivot', _placeholder('Pivot could not be rendered'), table_id=table_id)
    cats = data.get('categories') or []
    cols = data.get('metrics') or []
    totals = data.get('totals') or []
    grps = data.get('groups')
    if not cats:
        return _placeholder('No records')

    _CELL = 'border:0.5pt solid #D1D5DB;padding:3px 6px;'
    def num(v, m):
        return _esc(_pivot_fmt_num(v, m.get('format') or None, m.get('prefix') or '', m.get('suffix') or ''))
    head = '<tr>' + ('<th style="%stext-align:left;background:#F3F4F6">%s</th>' % (_CELL, _esc(str(state.get('rowsLabel') or body.get('rowsLabel') or '')))) + ''.join(
        '<th style="%stext-align:right;background:#F3F4F6">%s</th>' % (_CELL, _esc(str(m.get('label') or ''))) for m in cols) + '</tr>'
    out = []
    def tr(label, cells, bold=False, bg=None, indent=False):
        st = _CELL + ('font-weight:600;' if bold else '') + (('background:%s;' % bg) if bg else '')
        lab = ('<span style="padding-left:14px">%s</span>' % _esc(label)) if indent else _esc(label)
        out.append('<tr><td style="%stext-align:left">%s</td>%s</tr>' % (
            st, lab, ''.join('<td style="%stext-align:right">%s</td>' % (st, c) for c in cells)))
    if grps:
        for g in grps:
            subs = list(g.get('subtotals') or [])
            tr(str(g.get('label') or ''), [num(subs[i] if i < len(subs) else None, cols[i]) for i in range(len(cols))], bold=True, bg='#EEF1F5')
            gm = g.get('metrics') or []
            # T1031 S18 / T1086: the group's own rows, so paper matches the
            # screen row for row -- a year group prints its own months only,
            # and a text axis prints only the group's own labels.
            for _lbl, ri in _pivot_group_rows(g, cats):
                tr(_lbl, [num(_pivot_at((gm[i] or {}).get('data'), ri) if i < len(gm) else None, cols[i]) for i in range(len(cols))], indent=True)
    else:
        for ri, cat in enumerate(cats):
            tr(str(cat), [num(_pivot_at(m.get('data'), ri), m) for m in cols])
    tr('Total', [num(totals[i] if i < len(totals) else None, cols[i]) for i in range(len(cols))], bold=True, bg='#F3F4F6')
    return ('<table style="border-collapse:collapse;width:100%;font-size:9pt">'
            + '<thead>' + head + '</thead><tbody>' + ''.join(out) + '</tbody></table>')
