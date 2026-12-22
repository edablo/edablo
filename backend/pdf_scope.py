# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/pdf_scope.py -- T2493 (Gemini re-audit, R2-65/72/73): what a print state may
# say, and what only the widget's own setup says.
#
# A print state is JSON the browser wrote. It is the ONLY source for what the reader was
# looking at -- filter, search, sort, chosen view, open record -- and it must never be
# the source for what the widget IS: which table, which record layout, which picture
# column, whether label sheets are on, on whose behalf rows are read. Those come from the
# page config / record layout the server read itself. The dispatchers used to take them
# from the state, so a request could print any table of the tenant through any widget.
#
# bind_state() is the one place that decides, called once per widget before a painter
# sees the state. The painters below it stay as they were.
from .pdf_common import _placeholder, widget_config
from .pdf_limits import cap_state

# Page widget types that paint through the view path.
_VIEW_WIDGETS = ('data', 'table', 'master_detail', 'tree', 'map', 'linked', 'pivot')
_OWN_VIEW = {'table': 'table', 'tree': 'tree', 'map': 'route', 'pivot': 'pivot', 'master_detail': 'master_detail'}
_KNOWN_VIEWS = {'table', 'list', 'miniatures', 'gallery', 'kanban', 'calendar', 'timeline', 'tree', 'route', 'pivot',
                'chart', 'prodtree', 'master_detail', 'record_detail', 'scheduler', 'matrix', 'timer', 'scanner', 'alerts'}


def as_int(v):
    try:
        return int(v)
    except (TypeError, ValueError, OverflowError):
        return None


def widget_table(w):
    """The table the widget is set up on, as an int, or None (a tile nobody pointed at
    a table; an alert board, whose rules name their own)."""
    from .permissions import _widget_table_id      # deferred: permissions is heavy and tests stub it
    return as_int(_widget_table_id(w))


def _envelope(w):
    if isinstance(w.get('views'), list) and w['views']:
        return w
    env = widget_config(w).get('envelope')
    return env if isinstance(env, dict) else {}


def widget_views(w):
    """The views the designer gave the widget: on a page they sit on the widget, on a
    record card and in a master-detail inside config.envelope."""
    return [v for v in (_envelope(w).get('views') or []) if isinstance(v, dict)]


def _setup_values(node, key, out):
    """Every value stored under `key` anywhere in the widget's setup."""
    if isinstance(node, dict):
        for k, v in node.items():
            if k == key:
                out.append(v)
            _setup_values(v, key, out)
    elif isinstance(node, list):
        for v in node:
            _setup_values(v, key, out)
    return out


def shown_view(state):
    """The view name a state claims: its instrument kind, else its viewType."""
    kind = str(state.get('kind') or '').lower()
    if kind not in ('', 'view'):
        return kind
    return str(state.get('viewType') or 'table').lower()


def view_types(w):
    """The view names widget `w` can show. A saved type the server does not know prints
    as a table (that is what the screen falls back to), so it admits the table."""
    wtype = str(w.get('type') or '').lower()
    types = {str(v.get('type') or 'table').lower() for v in widget_views(w)}
    init = widget_config(w).get('_initViewType')
    if init and not types:
        types.add(str(init).lower())
    if wtype in _OWN_VIEW:
        types.add(_OWN_VIEW[wtype])
    if 'master_detail' in types:
        types.add('list')            # its left column is a list registered under the same id
    if types & {'list', 'miniatures'}:
        types |= {'list', 'miniatures'}
    if not types or types - _KNOWN_VIEWS:
        types.add('table')
    return types


def record_layout_id(w):
    """The record layout the designer picked for a master-detail (flat on the page
    widget, in the view's typeConfig on a record card), or None."""
    if str(w.get('type') or '').lower() == 'master_detail':
        return widget_config(w).get('recordLayoutId') or None
    for v in widget_views(w):
        if str(v.get('type') or '').lower() == 'master_detail':
            return (v.get('typeConfig') or {}).get('recordLayoutId') or None
    return None


def _bound_picture(w, holder, key):
    """`holder` (state.card / state.calendar) with its picture column kept only when the
    setup names that column."""
    val = holder.get(key)
    if val and str(val) not in {str(v) for v in _setup_values(w, key, []) if v}:
        return {**holder, key: None}
    return holder


def bind_state(w, state):
    """-> (state, refusal html or ''). The state with everything that is setup taken from
    the widget; a state that describes another table or a view the widget does not have is
    refused with a sentence, never printed as something else."""
    from .widget_context import tables_read
    if not isinstance(state, dict) or not state or state.get('kind') == 'beta':
        return (state if isinstance(state, dict) else {}), ''
    if set(state) <= {'__ctx', 'tz'}:
        return {}, ''                             # a filter label of a widget that was not on screen: no view state
    st = {k: v for k, v in state.items() if k not in ('actionWidgetId', 'pageId', 'widgetId')}
    for key in ('card', 'calendar', 'labels', 'kanban', 'tree', 'timeline', 'route', 'query', 'chartBody', 'body',
                'scheduler', 'matrix', 'timer', 'scanner', 'alerts', 'prodtree'):
        if key in st and st[key] is not None and not isinstance(st[key], dict):
            st[key] = None                        # a number, text or list where a painter expects an object
    cap_state(st)                                 # R2-67, R2-75

    own = widget_table(w)
    asked = st.get('tableId')
    if asked is not None:
        if own is not None and as_int(asked) != own or own is None and as_int(asked) not in tables_read(w):
            return {}, _placeholder('Not printed — this widget is set up on another table. Reload the page and print again')
        st['tableId'] = own if own is not None else as_int(asked)
    elif own is not None:
        st['tableId'] = own

    if str(w.get('type') or '').lower() in _VIEW_WIDGETS and shown_view(st) not in view_types(w):
        return {}, _placeholder('Not printed — this widget has no such view. Reload the page and print again')

    labels = st.get('labels')
    if labels and not any(isinstance(p, dict) and isinstance(p.get('labels'), dict) and p['labels'].get('enabled') is True
                          for p in _setup_values(w, 'pdf', [])):
        st['labels'] = None                       # T2055: label sheets are the designer's switch
    if isinstance(st.get('card'), dict):
        st['card'] = _bound_picture(w, st['card'], 'photoFieldId')
    if isinstance(st.get('calendar'), dict):
        cal = _bound_picture(w, st['calendar'], 'labelImageFieldId')
        if cal.get('specialDays'):
            want = cal['specialDays'] if isinstance(cal['specialDays'], dict) else {}
            mine = [s for s in _setup_values(w, 'specialDays', []) if isinstance(s, dict)]
            hit = next((s for s in mine if str(s.get('tableId')) == str(want.get('tableId'))), None)
            # the colour is the screen's resolved one (a var(--x) means nothing on paper)
            cal = {**cal, 'specialDays': {**hit, 'color': want.get('color')} if hit else None}
        st['calendar'] = cal
    if shown_view(st) == 'master_detail':
        st['recordLayoutId'] = record_layout_id(w)
    return st, ''


# ---------------------------------------------------------------- the stat tile
def _stored_where(src):
    """The condition of a tile (or of one source of a multi tile) as its setup stores it:
    -> (where, filters object or None). The filter object alone is enough for the server."""
    flt = src.get('filters') if isinstance(src.get('filters'), dict) and src['filters'].get('conditions') else None
    if flt:
        return '', flt
    old = src.get('filter')
    if isinstance(old, dict) and old.get('field') and old.get('value'):
        return '(%s,%s,%s)' % (old['field'], old.get('op') or 'eq', old['value']), None
    return str(src.get('where') or ''), None


def _live_where(state_src, table_id, stored):
    """The condition on screen (a section filter included) when the state speaks of the
    same table, else the stored one."""
    if isinstance(state_src, dict) and as_int(state_src.get('tableId')) == as_int(table_id):
        return str(state_src.get('where') or ''), state_src.get('filters') or None
    return _stored_where(stored)


def stat_query(w, state, host=None):
    """What a stat tile asks for: -> ('multi', {sources, formula}) | ('single', {...}) |
    (None, None). Table, field, function and formula are the setup's; only the condition
    comes from the screen. `host` = (table, row) of the record card the tile sits on."""
    cfg = widget_config(w)
    q = state.get('query') if isinstance(state.get('query'), dict) else {}
    multi = cfg.get('multiAgg') if isinstance(cfg.get('multiAgg'), dict) else None
    if multi:
        live = q.get('sources') if isinstance(q.get('sources'), dict) else {}
        out = {}
        for key, src in (multi.get('sources') or {}).items():
            if not isinstance(src, dict):
                continue
            where, flt = _live_where(live.get(key), src.get('tableId'), src)
            out[key] = {'tableId': src.get('tableId'), 'field': src.get('field'), 'fn': src.get('fn'),
                        'where': where, 'filters': flt}
            if host and src.get('hostLinkFieldId'):
                out[key].update(hostTable=host[0], hostRow=host[1], linkField=src['hostLinkFieldId'])
        return ('multi', {'sources': out, 'formula': multi.get('formula') or 'A'}) if out else (None, None)
    table_id = cfg.get('tableId')
    if not str(table_id or '').strip():
        return None, None
    where, flt = _live_where(q, table_id, cfg)
    if isinstance(flt, dict):
        import json
        flt = json.dumps(flt, ensure_ascii=False)
    return 'single', {'tableId': str(table_id), 'aggregation': str(cfg.get('aggregation') or 'count_records'),
                      'field': str(cfg.get('field') or ''), 'where': where, 'filters': str(flt or '')}
