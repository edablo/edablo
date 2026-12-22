# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/pdf_data.py  (T1481)
# The DATA layer of the print pipeline: the export matrix a printed view is
# painted from, the raw cells the matrix flattens away, the photo map built out
# of them, and the document-scoped page states every painter reads.
#
# WHY THIS IS ITS OWN MODULE, and why it must import nothing from the painters.
# These three functions used to live in pdf_render.py -- the HUB, which imports
# every painter. The painters need them, so five modules reached BACK into the hub
# with a deferred `from .pdf_render import ...` inside a function body, and the
# import graph grew six two-node cycles that were invisible at import time and
# only failed on the first render of a given widget type (a blank PDF, not an
# exception). Moving the data down turns each of those into a plain top-level
# import: the hub stands on the painters, the painters stand on the data, and the
# data stands on nothing above it. Keep it that way -- an import of any pdf_*
# painter here re-closes the cycle this module was cut to open.

import contextvars as _cv
import json

from .observability.swallow import swallowed
from .router_export import _build_export, _disp, _field_map, _fid_int
from .pdf_common import _PRINT_DRAFT, _PRINT_LOCALE, _PRINT_TZ
from .pdf_images import _inline_image, trust_row_files
from .tenant_context import require_table_in_tenant

# T297: the page's print states, document-scoped. Set once per document by the
# build_* entry points in pdf_render; read by any painter that needs a sibling
# widget's state (a master_detail cell reaching its record layout, above all).
_PAGE_STATES = _cv.ContextVar('pdf_page_states', default=None)

# T2493: the table of the record card whose widgets are being painted, or None on a page.
# Set by the server around each card widget. The export gate (T2455) finds a card widget
# only by its card's table, and the print never named it -- so every role but the owner
# got 403 on a record card with a linked list.
_HOST_RECORD = _cv.ContextVar('pdf_host_record', default=None)


def _doc_tz(states):
    """First tz any widget state reports -> the document's zone. None reported
    (an old client) -> '' -> the formatter falls back to UTC, i.e. what printed
    before T803."""
    for st in (states or {}).values():
        tz = st.get('tz') if isinstance(st, dict) else None
        if tz:
            return str(tz)
    return ''


def doc_tz(tz, states):
    """T2396: the zone of the person who pressed Print. The request names it; the widget
    states are the fallback for a tab opened before that, and the only source there was:
    a record without a linked table has no states, so its header clock ran on UTC while
    the table printed next to it ran on the viewer's."""
    return tz or _doc_tz(states)

# T45 S6 -- VIEWS PRINT AS THEY LOOK.
# A 'data' widget is not always a table: the same rows are shown as a list of cards,
# a gallery, a kanban board, a calendar or a timeline, and the printout has to match
# what the user chose. Everything below rides on ONE data call -- _build_export --
# which already gives us, per row: the role-gated values, number formatting, chip
# colours, the active filter/search/sort, optional grouping, AND the row id. So the
# card views need no second data path: they re-use the export matrix and simply paint
# it differently. Photos are the one thing the matrix flattens away (a file cell
# becomes its filename), so they are fetched ONCE for all rows and inlined as data:
# URIs (Chromium in the Gotenberg container cannot reach /api/file).





def _view_rows(state, current, page_id, wid):
    """The export matrix, keyed by fieldId. -> (rows, groups_present)

    rows = [{'kind':'data'|'group', 'rowid':int|None, 'label':str,
             'val': {fieldId: display_str}, 'chips': {fieldId: [(txt,bg,fg)]}}]
    The fieldId->column mapping is deterministic: _build_export walks body['columns']
    in order and drops ids that are not live fields, so filtering the request the same
    way reproduces its column order exactly."""
    tid = int(state.get('tableId') or 0)
    require_table_in_tenant(tid, (current or {}).get('tenant_id'))   # T2493 (R2-65): before anything is read about the table
    fmap = _field_map(tid)
    req = [f for f in (state.get('fieldIds') or []) if _fid_int(str(f)) in fmap]
    if not req:
        return [], False

    body = {
        'columns':      [{'fieldId': f} for f in req],
        'filters':      state.get('filters') or '',
        'groupBy':      state.get('groupBy') or [],
        'aggregations': [],                      # cards have no subtotals
        'search':       state.get('search') or '',
        'sort':         state.get('sort') or [],
        'rowOrder':     state.get('rowOrder') or [],
        'rowNumbers':   'none',                  # no lead column -> no index shift
        'pageId':       page_id,
        'widgetId':     wid,
        'dateDisplay':  True,          # T803: cards / calendar labels read this matrix too
        'tz':           _PRINT_TZ.get(),
        'draft':        _PRINT_DRAFT.get(),   # T882: resolve the widget in the printed namespace
        'recordTableId': _HOST_RECORD.get(),  # T2493
    }
    if isinstance(state.get('scopeRowIds'), list):
        body['scopeRowIds'] = state['scopeRowIds']

    _headers, erows, _models, _grouped = _build_export(tid, body, current,
                                                       locale=_PRINT_LOCALE.get())    # T1111
    idx = {f: i for i, f in enumerate(req)}
    out, has_groups = [], False
    for er in erows:
        kind = er.get('kind')
        if kind == 'group':
            has_groups = True
            cells = er.get('cells') or []
            out.append({'kind': 'group', 'rowid': None, 'label': _disp(cells[0] if cells else ''),
                        'val': {}, 'chips': {}})
            continue
        if kind != 'data':
            continue                              # subtotal / grand total: not a card
        cells = er.get('cells') or []
        chips = er.get('chips') or []
        out.append({
            'kind': 'data', 'rowid': er.get('rowid'), 'label': '',
            'val': {f: _disp(cells[i]) if i < len(cells) else '' for f, i in idx.items()},
            'chips': {f: (chips[i] if i < len(chips) else None) for f, i in idx.items()},
        })
    return out, has_groups

def _raw_cells(table_id, fids, rowids, current, page_id, wid):
    """{rowid: {fieldId: raw value}} for fields the export matrix flattens (files).
    ONE fetch for all rows."""
    fids = [f for f in (fids or []) if f]
    ids = [r for r in (rowids or []) if r is not None]
    if not fids or not ids:
        return {}
    from .router_baserow import get_table_data
    try:
        resp = get_table_data(table_id=str(table_id), limit=0, fields=','.join(str(f) for f in fids),
                              filters='', row_ids=','.join(str(i) for i in ids),
                              pageId=page_id, widgetId=wid, current=current)
        rows = trust_row_files(json.loads(resp.body).get('list', []))   # T2493: read by the server, for this document
    except Exception:   # T1511: empty cells here are indistinguishable from empty VALUES
        return swallowed('pdf_render._raw_cells', {}, table_id=table_id)
    fmap = _field_map(int(table_id))
    names = {f: fmap[_fid_int(str(f))][0] for f in fids
             if _fid_int(str(f)) is not None and _fid_int(str(f)) in fmap}
    return {r.get('Id'): {f: r.get(n) for f, n in names.items()} for r in rows if r.get('Id') is not None}
def _photo_map(table_id, photo_fid, rowids, current, page_id, wid):
    """{rowid: data-uri} for the card/calendar photo field. The export matrix
    flattens a file cell to its filename, so the raw values are fetched once and
    resolved through the shared _inline_image cache (T731)."""
    if not photo_fid:
        return {}
    raw = _raw_cells(table_id, [photo_fid], rowids, current, page_id, wid)
    out = {}
    for rid, vals in raw.items():
        uri = _inline_image(vals.get(photo_fid))
        if uri:
            out[rid] = uri
    return out
