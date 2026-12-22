# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/pdf_special_days.py -- T2151 (audit S-28b): a calendar's special days
# (T2050) on paper. Rules: frontend/src/widgets/Calendar/specialDays.js; the span
# walk is the shared one (calendar_spans). The rows come through get_table_data
# with the widget's own context, exactly the read useSpecialDays.js makes, so a role
# that cannot read the marker table gets no marks here either.
import json

from fastapi import HTTPException

from .calendar_spans import _span_keys
from .categorical_colors import categorical_tone   # T954
from .pdf_common import _esc, hex_color
from .router_baserow import get_table_data
from .router_export import _fid_int, _field_map, _flatten_cell
from .tenant_context import require_table_in_tenant

# SERIES_COLORS[4] (Calendar/useSpecialDays.js DEFAULT_COLOR). Only
# the record path without a client lands here; the client sends the colour it paints.
DEFAULT_COLOR = '#d54545'


def _color(raw):
    # The value lands in a style attribute, and the screen's var(--x) means nothing on paper.
    return categorical_tone(hex_color(raw, DEFAULT_COLOR))


def build_marks(rows, date_title, end_title, label_title, day_from, day_to):
    """Rows -> {iso: [label, ...]}: specialDays.buildSpecialDayMap."""
    out = {}
    for row in rows:
        raw = _flatten_cell(row.get(label_title)) if label_title else ''
        label = '' if raw is None else str(raw).strip()
        for key in _span_keys(row.get(date_title), row.get(end_title) if end_title else None, day_from, day_to):
            if day_from <= key <= day_to:
                out.setdefault(key, []).append(label)
    return out


def special_day_marks(cfg, day_from, day_to, current, page_id, widget_id):
    """-> ({iso: [labels]}, colour). No marks rather than no printout when the read
    is refused or the setup points at a field that is gone."""
    color = _color((cfg or {}).get('color'))
    try:
        tid = int((cfg or {}).get('tableId'))
    except (TypeError, ValueError):
        return {}, color
    try:
        require_table_in_tenant(tid, (current or {}).get('tenant_id'))   # T2493 (R2-65): before anything is read about the table
        fmap = _field_map(tid)
        title = lambda key: (fmap.get(_fid_int(str(cfg.get(key) or ''))) or (None,))[0]
        date_t, end_t, label_t = title('dateFieldId'), title('endFieldId'), title('labelFieldId')
        if not date_t:
            return {}, color
        fids = [_fid_int(str(cfg.get(k) or '')) for k in ('dateFieldId', 'endFieldId', 'labelFieldId')]
        fields = ','.join('field_%d' % f for f in dict.fromkeys(fids) if f in fmap)
        resp = get_table_data(table_id=str(tid), limit=0, fields=fields, filters='', row_ids='',
                              pageId=page_id, widgetId=widget_id, current=current)
    except HTTPException as exc:
        if exc.status_code in (400, 403, 404):
            return {}, color
        raise
    return build_marks(json.loads(resp.body).get('list', []), date_t, end_t, label_t, day_from, day_to), color


def _special_day_css(color):
    return 'background:color-mix(in srgb,%s 16%%,#ffffff);' % _esc(color)


def _special_day_label(text, color):
    if not text:
        return ''
    style = 'color:%s;' % _esc(color) if color else ''
    return ' <span class="cal-s" style="font-weight:500;%s">%s</span>' % (style, _esc(text))
