# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/pdf_paint.py  (T45 / T1179 S2)
# Colour rules for a printed row: evaluating a rule against a value, deciding
# readable text on a background, and building the per-row paint map the table and
# card renderers consume.
#
# T1481: the paragraph below came with them from pdf_render, where it had been
# left behind explaining code that no longer lived there.
#
# ── T288: colour rules on paper ──────────────────────────────────────────────
# The client ships each rule's conditions PRE-CONVERTED to the backend filter
# JSON (toWhereString -- the same string its own filters travel as), so rules are
# resolved by the SAME engine that filters data: one id-only query per rule,
# first-match-wins by membership. No second evaluator to drift, and the grid's
# virtualization is irrelevant -- the client never needed the rows, only the
# rule definitions. The query intentionally runs WITHOUT the widget's own
# filters/search: membership is only ever tested against rows that already made
# it onto paper (a subset of the widget scope), so a superset id-set is
# harmless and the merge fragility is avoided. scopeRowIds still applies to
# keep linked-grid sets small.
#
# Colour semantics mirror the screen exactly (TableBody / Calendar / Timeline /
# ListView / Gallery / Kanban all share them via resolveChannelColor):
#   background rule hue  -> pastel mix (mixWithWhite @ ROW_BG_DIM_RATIO 0.22)
#   background fromField -> the chip colour as-is (final), chip fg for text
#   leftBorder (both)    -> raw hue, 3px
# Paper is always light-mode, so the dark-mode rgba branch is not ported.
#

from .router_export import (_build_export,
)
from .observability.swallow import swallow, swallowed
from .pdf_limits import dicts, doc_note, MAX_COLOR_RULES
from .categorical_colors import categorical_tone   # T954
from .pdf_common import hex_color, _REFLECT_COLORS, _PRINT_DRAFT, _PRINT_LOCALE
from .chip_colors import ROW_BG_DIM_RATIO, mix_white

def _rule_lum(hex_str):
    c = (hex_str or '').replace('#', '')
    if len(c) < 6:
        return 1.0
    try:
        r = int(c[0:2], 16) / 255.0; g = int(c[2:4], 16) / 255.0; b = int(c[4:6], 16) / 255.0
    except ValueError:
        return 1.0
    return 0.299 * r + 0.587 * g + 0.114 * b

def _eval_color_rule(value, rules):
    """Port of StatTile/index.jsx evalColorRules: first matching rule (by numeric
    comparison), else the 'otherwise' rule, else None. `value` None -> None."""
    if not rules or value is None:
        return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        return next((r for r in rules if r.get('operator') == 'otherwise'), None)
    for r in rules:
        op = r.get('operator')
        if op == 'otherwise':
            return r
        try:
            rv = float(r.get('value') or 0)
        except (TypeError, ValueError):
            rv = 0.0
        hit = (op == '=' and num == rv) or (op == '!=' and num != rv) or \
              (op == '>' and num > rv) or (op == '<' and num < rv) or \
              (op == '>=' and num >= rv) or (op == '<=' and num <= rv)
        if hit:
            return r
    return next((r for r in rules if r.get('operator') == 'otherwise'), None)

def _mix_white(hex_str, ratio=ROW_BG_DIM_RATIO):
    """The row-tint default over the ONE mix (chip_colors.mix_white).

    T1485: kept as a name, not as an implementation -- pdf_render re-exports it
    as part of the paint facade, and every caller in this module wants the row
    tint rather than the chip ratio."""
    return mix_white(hex_str, ratio)

def _text_on(hex_str):
    """Port of chipColors.textOnHex: dark text on light bg, white on dark."""
    return '#374151' if _rule_lum(hex_str) > 0.55 else '#ffffff'

def _color_rule_sets(table_id, state, channel_rules, current, page_id, wid, probe_fid):
    """Ordered [(hex, {rowid})] for one channel -- one id-only export query per
    rule (rule conditions + scopeRowIds only, see block comment). A rule that
    fails to query resolves to no rows rather than failing the document."""
    out = []
    rules = dicts(channel_rules)
    if len(rules) > MAX_COLOR_RULES:      # each rule is a query over the table
        doc_note('Only the first %d of %d colour rules were applied' % (MAX_COLOR_RULES, len(rules)))
    for r in rules[:MAX_COLOR_RULES]:
        where, color = r.get('where'), categorical_tone(hex_color(r.get('color')))
        if not where or not color or probe_fid is None:
            continue
        body = {'columns': [{'fieldId': probe_fid}], 'filters': where, 'groupBy': [],
                'aggregations': [], 'search': '', 'sort': [], 'rowOrder': [],
                'rowNumbers': 'none', 'pageId': page_id, 'widgetId': wid,
                'draft': _PRINT_DRAFT.get()}   # T882: same namespace as the document
        if isinstance(state.get('scopeRowIds'), list):
            body['scopeRowIds'] = state['scopeRowIds']
        try:
            _h, ers, _m, _g = _build_export(int(table_id), body, current,
                                            locale=_PRINT_LOCALE.get())               # T1111
            out.append((color, {e.get('rowid') for e in ers
                                if e.get('kind') == 'data' and e.get('rowid') is not None}))
        except Exception:   # noqa: BLE001 -- one bad rule paints nothing; the document still prints
            swallow('pdf_paint._color_rule_sets', table_id=table_id, widget_id=wid)
            continue
    return out

def _chip_probe(table_id, state, fids, current, page_id, wid):
    """{rowid: {fid: chips}} for the fromField channel fields -- used by the TABLE
    path, where row chips are positional over VISIBLE columns only (a hidden
    channel field has no chip). One extra query for all rows of the widget scope."""
    fids = [f for f in (fids or []) if f]
    if not fids:
        return {}
    body = {'columns': [{'fieldId': f} for f in fids], 'filters': state.get('filters') or '',
            'groupBy': [], 'aggregations': [], 'search': state.get('search') or '',
            'sort': [], 'rowOrder': [], 'rowNumbers': 'none',
            'pageId': page_id, 'widgetId': wid,
            'draft': _PRINT_DRAFT.get()}   # T882: same namespace as the document
    if isinstance(state.get('scopeRowIds'), list):
        body['scopeRowIds'] = state['scopeRowIds']
    try:
        _h, ers, _m, _g = _build_export(int(table_id), body, current,
                                        locale=_PRINT_LOCALE.get())                   # T1111
    except Exception as exc:
        # T1340: {} paints NOTHING, which on paper is indistinguishable from "no colour
        # rule matched any row" -- the document looks finished and is wrong. Countable.
        return swallowed('pdf_paint.export_failed', {}, table_id=table_id,
                         widget_id=wid, error=type(exc).__name__)
    out = {}
    for e in ers:
        if e.get('kind') != 'data' or e.get('rowid') is None:
            continue
        ch = e.get('chips') or []
        out[e['rowid']] = {f: (ch[i] if i < len(ch) else None) for i, f in enumerate(fids)}
    return out

def _build_row_paint(table_id, state, cr, current, page_id, wid, probe_fid, need_probe=False):
    """-> paint(rowid, chips_dict) -> (bg, fg, border_hex) or None when colour
    reflection is off / no colour config. cr = the print-ready colorRules dict
    (top-level for most views, nested under state['calendar'] for the calendar --
    the caller digs it out). chips_dict may be None (table path with
    need_probe=True fetches its own)."""
    if not _REFLECT_COLORS.get() or not isinstance(cr, dict):
        return None
    if not (cr.get('background') or cr.get('leftBorder')
            or cr.get('backgroundField') or cr.get('leftBorderField')):
        return None
    bg_sets = _color_rule_sets(table_id, state, cr.get('background'), current, page_id, wid, probe_fid)
    bd_sets = _color_rule_sets(table_id, state, cr.get('leftBorder'), current, page_id, wid, probe_fid)
    probe = _chip_probe(table_id, state, [cr.get('backgroundField'), cr.get('leftBorderField')],
                        current, page_id, wid) if need_probe else {}

    def _field_chip(rowid, chips, fid):
        if not fid:
            return None
        ch = (chips or {}).get(fid) or (probe.get(rowid) or {}).get(fid)
        return ch[0] if ch else None

    def paint(rowid, chips=None):
        bg = fg = bd = None
        for hex_, ids in bg_sets:
            if rowid in ids:
                bg = _mix_white(hex_)
                fg = _text_on(bg)
                break
        if bg is None:
            c = _field_chip(rowid, chips, cr.get('backgroundField'))
            if c:
                bg, fg = c[1], c[2]
        for hex_, ids in bd_sets:
            if rowid in ids:
                bd = hex_
                break
        if bd is None:
            c = _field_chip(rowid, chips, cr.get('leftBorderField'))
            if c:
                bd = c[1]
        return (bg, fg, bd) if (bg or bd) else None
    return paint

def _paint_css(p, border_px=3):
    """Inline style for a paint() result: background+text and/or left border."""
    if not p:
        return ''
    bg, fg, bd = (hex_color(c) for c in p)
    s = ''
    if bg:
        s += 'background:%s;' % bg
        if fg:
            s += 'color:%s;' % fg
    if bd:
        s += 'border-left:%dpx solid %s;' % (border_px, bd)
    return s