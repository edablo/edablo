# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/pdf_stat.py -- the printed StatTile, on its own.
#
# T1354: split out of pdf_render.py, which sat at EXACTLY its size ratchet (1174
# of 1174). A cap that can only fall means a file at the cap refuses every next
# change, however good -- T1342 was finished and blocked by 19 lines. This is the
# one block that buys real headroom, and it turned out to be cheap: `_render_stat`
# has a single caller (the `stat` branch of `_render_widget`), `_HEADING_PX` has a
# single consumer (this function), and every name it reads already lives in a
# module that does not import pdf_render -- so nothing here closes a cycle.
#
# The `_widget_box` mentioned in the comment below is NOT called from here. It
# reads what this function stashes in `_STAT_STYLES`, one direction only; that
# supposed cycle was the reason the split looked expensive, and it does not exist.
#
# A MOVE, not a rewrite: the body is byte-identical to what pdf_render held.
# Verified the way the T1179 split was -- the same drill PDF rendered on the
# deployed pre-split build and on this one, byte sizes compared.
import json

from fastapi import HTTPException

from .observability.swallow import swallow
from .pdf_common import (
    _esc, _placeholder, widget_config, widget_id_of, _widget_title,
    _REFLECT_COLORS, _STAT_STYLES,
)
from .pdf_paint import _eval_color_rule, _rule_lum
from .router_export import _disp, _fmt_num

_HEADING_PX = {'xs': 12, 'sm': 14, 'md': 18, 'lg': 22, 'xl': 28, '2xl': 34, '3xl': 40}


def _render_stat(w, state, current, page_id):
    from .router_stat import get_stat, get_stat_multi        # local: avoid import cycle
    wid = widget_id_of(w)
    cfg = widget_config(w)
    q = state.get('query') or {}
    value, field_meta = None, None
    if state.get('mode') != 'multi' and not str(q.get('tableId') or '').strip():
        # T2481: a tile nobody pointed at a table yet. Nothing to ask the server and
        # nothing went wrong -- reporting it as an error filled GlitchTip (#394).
        return _placeholder('Stat not configured')
    try:
        if state.get('mode') == 'multi':
            resp = get_stat_multi(
                body={'sources': q.get('sources') or {}, 'formula': q.get('formula') or 'A',
                      'pageId': page_id, 'widgetId': wid},
                current=current)
            value = (json.loads(resp.body) or {}).get('value')
        else:
            resp = get_stat(
                tableId=str(q.get('tableId') or ''),
                aggregation=str(q.get('aggregation') or 'count_records'),
                field=str(q.get('field') or ''),
                where=str(q.get('where') or ''),
                filters=str(q.get('filters') or ''),
                pageId=page_id, widgetId=wid,
                # THIRD occurrence of the same trap (T1111 pivot export, T1076
                # section rule, now every printed stat tile). get_stat is a
                # DECORATED endpoint: an argument left out does not arrive as
                # None, it arrives as the FastAPI `Query(None)` default object,
                # which is TRUTHY -- so `if hostTable and hostRow and linkField`
                # fired for every in-process caller and require_table_in_tenant
                # raised TypeError on int(Query). The except below turned that
                # into the "Value unavailable" placeholder, so EVERY stat tile
                # printed blank on every print route (page, section, widget,
                # drill) while the screen showed the number. An in-process caller
                # of a decorated endpoint owns its WHOLE signature.
                hostTable=None, hostRow=None, linkField=None,
                current=current)
            data = json.loads(resp.body) or {}
            value, field_meta = data.get('value'), data.get('fieldMeta')
    except HTTPException as exc:
        # T2481: 403/404 is the server's ANSWER (table gone, role blocked), not a
        # fault: the tile prints what the screen shows, GlitchTip hears nothing.
        # Anything else (400 = we built a bad request, 5xx) is still reported.
        if exc.status_code not in (403, 404):
            swallow('pdf_render._render_stat', widget_id=wid, mode=state.get('mode'),
                    status=exc.status_code)
        return _placeholder('Value unavailable')
    except Exception:
        # T1117: the placeholder is a fine fallback, the SILENCE was not -- this is
        # the except that turned the T1101 signature change into a blank box in
        # every printed tile with nothing in the journal to say why.
        swallow('pdf_render._render_stat', widget_id=wid, mode=state.get('mode'))
        return _placeholder('Value unavailable')

    if value is None:
        txt = '—'
    elif field_meta and isinstance(value, (int, float)) and not isinstance(value, bool):
        txt = _fmt_num(value, (field_meta.get('prefix') or '', field_meta.get('suffix') or '',
                               field_meta.get('decimalPlaces'), str(field_meta.get('separator') or '').upper()))
    else:
        txt = _disp(value)

    size = _HEADING_PX.get(cfg.get('textSize') or 'md', 18) + 10
    desc = (cfg.get('description') or '').strip() if (cfg.get('descriptionMode') or 'visible') != 'off' else ''
    vstyle = 'font-size:%dpx' % size
    # T45 S7: reflect the tile's colour rule onto paper. Value colour goes inline on
    # .stat-v; the tile tint is stashed for _widget_box to paint onto the whole cell.
    if _REFLECT_COLORS.get():
        rule = _eval_color_rule(value, cfg.get('colorRules'))
        if rule and rule.get('color'):
            col = rule['color']
            vstyle += ';color:%s' % ('#6b7280' if _rule_lum(col) > 0.7 else col)
            if rule.get('applyBg', True):
                bg = '#ffffff' if col == '#ffffff' else (col + '22')
                styles = _STAT_STYLES.get()
                if styles is not None:
                    frame = (cfg.get('frameStyle') or 'none')
                    border = (';border:1px solid %s' % (col + '55')) if frame in ('border', 'card') else ''
                    styles[wid] = 'background:%s;border-radius:8px;padding:8px 10px%s;' % (bg, border)
    # S9: title lives INSIDE the tile, below the value, like the on-screen StatTile
    # (value -> title -> description), aligned per cfg.align (default centre).
    title = _widget_title(w, state)
    align = (cfg.get('align') or 'center')
    _AL = {'left': ('flex-start', 'left'), 'center': ('center', 'center'), 'right': ('flex-end', 'right')}
    _ai, _ta = _AL.get(align, _AL['center'])
    sstyle = 'align-items:%s;text-align:%s' % (_ai, _ta)
    title_html = ('<div class="stat-t">' + _esc(title) + '</div>') if title else ''
    desc_html = ('<div class="stat-d">' + _esc(desc) + '</div>') if desc else ''
    return ('<div class="stat" style="%s"><div class="stat-v" style="%s">%s</div>%s%s</div>'
            % (sstyle, vstyle, _esc(txt), title_html, desc_html))
