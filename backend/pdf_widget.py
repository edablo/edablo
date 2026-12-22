# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/pdf_widget.py -- T1415: the per-type dispatch of a PAGE widget, out of pdf_render.py.
#
# pdf_render.py had reached its size ratchet (1034/1034) and is 1001 after this
# move. The tail of the old _render_widget already left for pdf_instruments.py
# (T1399: a registry, so a new instrument costs the hub nothing); this is the
# HEAD -- "which painter for which widget type" -- moved out the same way, so the
# next view type or placeholder rule costs the hub nothing either.
#
# 1001 is a FLOOR, not headroom, and this extraction is a MOVE TO REPEAT rather
# than a one-off tidy: the hub fills again, and the next author will otherwise be
# squeezing logic into its last two lines exactly as T1414 had to. When it does,
# take the next coherent piece out the same way instead of raising the baseline. Behaviour is byte-for-byte the
# old function's; the callers in pdf_render (page, drill, widget, record-surface
# builders) call render_widget() and nothing else changed.
#
# T1481: THE VIEW DISPATCH LIVES HERE TOO. `_render_view` -- which painter for
# which VIEW type -- is the same question one level down, and it sat in the hub
# only because that is where the file was born. Both dispatchers being in one
# module is what let the painters come out of the hub: this module now imports
# them (pdf_views, pdf_pivot, pdf_stat, pdf_chart, pdf_images, pdf_data) at
# module scope instead of reaching back into pdf_render from inside a function
# body. `_render_master_record` came with it, because it is the master_detail arm
# of that dispatch and its only caller.
#
# ONE deferred import survives, and it is not tidiness debt: pdf_record's
# `_render_record_widget` needs `_render_view` for a linked view, and this module
# needs pdf_record for the master_detail arm. View and record paint each other --
# a record section holds a view, a view can be a record -- so the recursion is in
# the DOMAIN, not in the file layout, and no arrangement of modules removes it.
# It is declared once, in pdf_record, next to the call that needs it.
#
# Order of the checks is part of the contract (T1414): the beta gate answers
# BEFORE the type dispatch, so a view and an instrument gated off this channel
# print the same placeholder; test_pdf_beta_placeholder.py asserts both.
import contextvars as _cv
import json
import os

from .observability.swallow import swallowed
from .router_export import _field_map
from .pdf_common import (_placeholder, _render_text, _ctx_line, widget_id_of, _active_view,
                         _record_header_html, _PRINT_DRAFT,
)
from .pdf_instruments import render_instrument, _INSTRUMENTS
from .pdf_data import _view_rows, _photo_map, _PAGE_STATES
from .pdf_paint import _build_row_paint
from .pdf_chart import _render_chart
from .pdf_images import _render_image, trust_row_files
from .pdf_pivot import _render_pivot
from .pdf_prodtree import render_prodtree   # T2243
from .pdf_limits import paint_guard   # T2493
from .pdf_scope import bind_state   # T2493
from .pdf_stat import _render_stat
from .pdf_labels import render_labels, label_state   # T1530 / T2055
from .pdf_special_days import special_day_marks   # T2151
from .pdf_views import (_render_table, _render_cards, _render_kanban, _render_tree, _render_route,
                        _render_calendar, _render_timeline,
)
from .pdf_record import _RecordCtx, _pdf_roles, record_sections, _render_record_section

# T1373 S2/S3: instrument kinds that are also view types.
# T1444: DERIVED from the instrument registry, not hand-written. A literal is
# correct on the day it is typed and silently wrong on the day a seventh
# instrument becomes a view type -- the KL-700 shape, which is the very thing
# the dispatcher below stopped doing. Timer is the live example: it publishes
# kind 'view' / viewType 'timer' and works today only because 'timer' happens to
# be a widget type too. Reading the registry covers a new instrument the moment
# it is registered, which is the one moment its author is certainly looking at
# this vocabulary.
# check_print_parity.py parses this line; it understands both this shape and the
# old literal since a603de91, and says so by name if a third shape appears.
_INSTRUMENT_VIEW_KINDS = frozenset(_INSTRUMENTS)


def _view_type_for_placeholder(w):
    """The view type whose absence we are about to explain, for the WORDING of a
    "not printed" placeholder -- never for painting.

    T1444: this used to be `views[0].type`, its own weaker copy of a question
    pdf_common already answers. With no print state the reader's view is unknown,
    but the widget's DEFAULT is knowable (`viewAccess.defaultViewId`), and when
    the default is not the first entry -- a Table added after a Scheduler and made
    default -- the old rule named the wrong view in the sentence. This module
    warns about exactly that class two branches down ("names the wrong culprit").
    """
    v = _active_view(w, {}) or {}
    vt = (v.get('type') or '').lower()
    if vt:
        return vt
    cfg = w.get('config')
    return ((cfg.get('_initViewType') or '').lower() if isinstance(cfg, dict) else '')


@paint_guard      # T2493 (R2-71, R2-75)
def render_widget(w, states, current, page_id):
    wtype = (w.get('type') or '').lower()
    wid = widget_id_of(w)
    state, refused = bind_state(w, (states or {}).get(wid) or {})     # T2493 (R2-65/73): the setup says what the widget is
    if refused:
        return refused
    if state.get('kind') == 'beta':   # T1414: gated off this channel, not merely absent -- BEFORE the type dispatch, so views and instruments answer alike
        return _placeholder('Not printed — %s is in beta and is not available on this channel' % str(state.get('label') or 'this widget')[:80])   # T2493 (R2-79): _placeholder escapes

    # T1373 S2: an instrument that is ALSO a view type (scheduler, later matrix) publishes the
    # same state as the standalone widget (kind = its instrument name; its painter fetches its
    # own rows through _view_rows), so a data widget whose active view is one of them prints
    # through the instrument registry BEFORE the view path -- one fetch, the painter's own.
    if wtype == 'data' and state.get('kind') in _INSTRUMENT_VIEW_KINDS:
        return render_instrument(w, state.get('kind'), state, current, page_id)
    if wtype in ('data', 'table', 'master_detail', 'tree', 'map'):   # T1395 tree / T1396 map = view path (order/scope in state)
        if not state:
            # T1373 S4: WHICH placeholder depends on what this widget would have
            # shown, and once an instrument is also a view type the widget TYPE no
            # longer tells us -- a route map inside a data widget arrives here as
            # 'data'. Keyed on the widget type alone (as this was until S4), the map
            # fell through to the generic sentence below, which is TRUE but names the
            # wrong culprit: the reader did open the view, the planner simply had no
            # route to show. That is routine rather than rare, because the map
            # discards its plan whenever the stop set changes and T1404's user
            # filters change exactly that. Same trap as T1414, so: resolve the view
            # type once, for the whole adapter family, and let each say its own line.
            vt = _view_type_for_placeholder(w) if wtype == 'data' else ''
            if wtype == 'map' or vt == 'route':   # T1396: no plan, no route on paper
                return _placeholder('Not printed — no route was planned on screen')
            if vt in _INSTRUMENT_VIEW_KINDS:
                # the instrument registry already owns its own no-state wording
                # (pdf_instruments._Instrument.no_state) -- ask it rather than
                # keeping a second copy of those sentences here.
                return render_instrument(w, vt, {}, current, page_id)
            return _placeholder('Not printed — this view was not open (its filters could not be reproduced)')
        if state.get('kind') == 'chart' or state.get('viewType') == 'chart':
            return _render_chart(w, state, current, page_id)
        # T1444: ask the STATE what it is, not the widget. A data widget whose
        # active view is an instrument publishes that in its state, and routing on
        # the widget's type instead meant such a view fell through to the default
        # table renderer -- the KL-700 shape, one step from happening the moment
        # timer joins the view types (it already publishes viewType 'timer').
        skind = (state.get('kind') or '').lower()
        sview = (state.get('viewType') or '').lower()
        for cand in (skind, sview):
            if cand in _INSTRUMENTS:
                return render_instrument(w, cand, state, current, page_id)
        return _ctx_line(state) + _render_view(w, state, current, page_id)     # T45 S6: prints AS the view looks (T743: with its filter label)
    if wtype == 'pivot':
        # T1031 S12fx2: a STANDALONE pivot widget (not just the linked view)
        # -- without this branch the tail's return '' dropped it from page
        # PDFs silently, no placeholder, which is exactly the reported hole.
        if not state:
            return _placeholder('Not printed — pivot state unavailable')
        return _render_pivot(w, state, current, page_id)
    if wtype == 'chart':
        if not state:
            return _placeholder('Not printed — chart state unavailable')
        return _render_chart(w, state, current, page_id)
    if wtype == 'stat':
        if not state:
            return _placeholder('Not printed — tile state unavailable')
        return _render_stat(w, state, current, page_id)
    if wtype == 'text':
        return _render_text(w)
    if wtype == 'image':
        return _render_image(w, current)
    return render_instrument(w, wtype, state, current, page_id)   # T1399 (keeps T1342's placeholder)


_MD_DEPTH = _cv.ContextVar('pdf_master_depth', default=0)
_MAX_MD_DEPTH = 2


def _render_master_record(w, state, current, page_id):
    """T2493 (R2-72): a card inside a card inside a card ... A record layout may hold a
    linked list shown as master-detail, whose record has a layout holding the first table
    again; nothing ended that chain."""
    depth = _MD_DEPTH.get()
    if depth >= _MAX_MD_DEPTH:
        return _placeholder('Not printed — a record inside a record inside a record. Open it and print it there')
    tok = _MD_DEPTH.set(depth + 1)
    try:
        return _master_record_html(w, state, current, page_id)
    finally:
        _MD_DEPTH.reset(tok)


def _master_record_html(w, state, current, page_id):
    """T297: a master_detail cell prints the SELECTED record through its record
    layout -- the list half is navigation chrome, the record IS the content the
    user is looking at. Same trust model as /api/pdf/record: the layout comes off
    disk (draft namespace only for designers, via the page's own draft flag), the
    row through get_table_data (tenant guard + role strip), and the sections pass
    the caller's role gate (record_sections + _pdf_roles; View-As aware since
    T889)."""
    from .router_baserow import get_table_data
    from .permissions import interface_namespace
    from .recordlayout_schema import normalize_record_layouts
    from .tenant_context import require_table_in_tenant
    from .tenant_paths import record_layouts_dir

    table_id, row_id = state.get('tableId'), state.get('selectedRowId')
    if table_id is None:
        return _placeholder('Master-detail is not configured')
    if row_id is None:
        return _placeholder('No record selected')
    try:
        tid, rid = int(table_id), int(row_id)
    except (TypeError, ValueError):
        return _placeholder('No record selected')
    try:
        require_table_in_tenant(tid, current.get('tenant_id'))
    except Exception:
        return swallowed('pdf_render._render_master_record', _placeholder('Record not available'), table_id=table_id)

    ns = interface_namespace(current, _PRINT_DRAFT.get())
    path = os.path.join(record_layouts_dir(current.get('tenant_id'), ns), '%d.json' % tid)
    if not os.path.exists(path):
        return _placeholder('This table has no record layout')
    try:
        with open(path, encoding='utf-8') as f:
            cfg = normalize_record_layouts(json.load(f), tid)
    except Exception:
        return swallowed('pdf_render._render_master_record', _placeholder('Record layout could not be read'), table_id=table_id)
    layouts = [l for l in (cfg.get('layouts') or []) if isinstance(l, dict)]
    if not layouts:
        return _placeholder('This table has no record layout')
    # T931: same rule as the screen (T913/T927) -- an unpicked or deleted layout
    # prints a placeholder saying so, never a stand-in. Substituting here was the
    # quietest version of the bug: the widget renders nothing on screen while the
    # printout shows a layout the designer never chose.
    lid = state.get('recordLayoutId')
    if not lid:
        return _placeholder('No record layout selected')
    layout = next((l for l in layouts if l.get('layoutId') == lid), None)
    if layout is None:
        return _placeholder('This record layout no longer exists')

    try:
        resp = get_table_data(table_id=str(tid), limit=1, fields='', filters='', row_id=rid,
                              pageId=page_id, widgetId=widget_id_of(w) or None, current=current)   # T2493 (R2-72): as the screen asks
        recs = trust_row_files(json.loads(resp.body).get('list') or [])   # T2493
    except Exception:
        recs = []
    if not recs:
        return _placeholder('Record not found')

    fmap = _field_map(tid)
    ctx = _RecordCtx(tid, rid, recs[0], fmap, _PAGE_STATES.get() or {}, current)
    secs = record_sections(layout, _pdf_roles(current), ctx, page_id)
    # T315: the record's header canvas leads the printout, same as /api/pdf/record.
    html = _record_header_html(layout, ctx) + \
        ''.join(p for p in (_render_record_section(s, ctx, page_id) for s in secs) if p)
    return html or _placeholder('Record layout is empty')


def _render_view(w, state, current, page_id):
    """Dispatch on the view the user is ACTUALLY looking at."""
    vt = str(state.get('viewType') or ('table' if state.get('kind') == 'table' else '')).lower()
    wid = widget_id_of(w)      # T2493 (R2-65): on whose behalf rows are read is never the browser's word

    # T2055: the LABEL SHEET answers before ANY view painter, the table included.
    # It used to be checked further down, after `if vt in ('', 'table')` had
    # already returned the table -- so the one view the print button is most
    # visible on printed a plain table for every "Print labels" click, silently.
    # Measured on wingtip 2026-10-26: QR picked, table came out.
    _labels = state.get('labels') or {}
    if _labels.get('on') and vt not in ('record_detail', 'master_detail', 'pivot'):
        rows, _grouped = _view_rows(label_state(state, _labels), current, page_id, wid)
        return render_labels(rows, _labels)

    if state.get('kind') == 'chart' or vt == 'chart':   # T2169 S2: a linked chart view (record card)
        return _render_chart(w, state, current, page_id)
    if vt == 'prodtree':
        return render_prodtree(state)                        # T2243: painted from the snapshot, no query
    if vt in ('', 'table'):
        return _render_table(w, state, current, page_id)
    if vt == 'pivot':
        return _render_pivot(w, state, current, page_id)     # T1031 S12
    if vt == 'record_detail':
        return _placeholder('Record view — not printed here (use a PDF button on the record)')
    if vt == 'master_detail':
        return _render_master_record(w, state, current, page_id)    # T297

    rows, _grouped = _view_rows(state, current, page_id, wid)
    if not rows:
        return _placeholder('No records')

    # T288: one painter per widget -- chips for the fromField channels are already
    # in the rows (the client appends the channel fieldIds to the fetch list).
    # The calendar nests its colorRules inside state['calendar'] (T287 contract).
    probe_fid = next(iter(state.get('fieldIds') or []), None)
    cr = state.get('colorRules') or (state.get('calendar') or {}).get('colorRules')
    paint = _build_row_paint(state.get('tableId'), state, cr, current, page_id, wid, probe_fid)

    # T1530: the LABEL SHEET is a MODE of this view, not a fourth print surface
    # (the maintainer 2026-09-12) -- it still goes through `_view_rows`, so the scope the
    # reader chose (selection / whole view / active filter) and sorting arrive
    # resolved by the same code as every other printed view. T2055 moved the
    # check to the top of _render_view, before the table branch.

    card = state.get('card') or {}
    photos = {}
    if card.get('photoFieldId') and vt in ('list', 'gallery', 'kanban', 'miniatures', 'tree'):
        photos = _photo_map(state.get('tableId'), card['photoFieldId'],
                            [r['rowid'] for r in rows if r['kind'] == 'data'], current, page_id, wid)
    # T291/T298: the calendar's label thumbnail rides the same photo pipeline the
    # cards use -- but fetched LAZILY, for the events the grid will actually
    # print. Prefetching for the first N rowids of the whole query sliced BEFORE
    # the month/day filter, so on a table holding years of events none of the
    # prefetched ids landed in the printed month and every chip came out bare.
    _cal_cfg = state.get('calendar') or {}
    photo_fetch = None
    if vt == 'calendar' and _cal_cfg.get('labelImageFieldId'):
        _pf_tid, _pf_fid = state.get('tableId'), _cal_cfg['labelImageFieldId']
        photo_fetch = lambda ids: _photo_map(_pf_tid, _pf_fid, ids, current, page_id, wid)

    if vt in ('list', 'miniatures'): return _render_cards(rows, card, photos, layout='list', paint=paint)
    if vt == 'gallery': return _render_cards(rows, card, photos, layout='gallery', paint=paint)
    if vt == 'kanban': return _render_kanban(rows, state.get('kanban') or {}, card, photos, paint=paint)
    if vt == 'tree': return _render_tree(rows, state.get('tree') or {}, card, photos, paint=paint)   # T1395
    if vt == 'route': return _render_route(rows, state.get('route') or {}, state.get('fieldIds'), paint=paint)   # T1396: pins' order via rowOrder; T1437: paint, built above like every view -- route just never asked
    if vt == 'calendar':
        _sd = _cal_cfg.get('specialDays')   # T2151: read through the same gate the screen's fetch goes through
        _special = (lambda a, b: special_day_marks(_sd, a, b, current, page_id, wid)) if _sd else None
        return _render_calendar(rows, _cal_cfg, paint=paint, photo_fetch=photo_fetch, special=_special)
    if vt == 'timeline': return _render_timeline(rows, state.get('timeline') or {}, paint=paint)
    return _render_table(w, state, current, page_id)     # unknown type -> the safe default
