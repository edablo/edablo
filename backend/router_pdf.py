# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/router_pdf.py
# T45 -- POST /api/pdf/page: server-side PDF of a page (or one section of it).
#
# Trust model is the panel's usual one, unchanged: the LAYOUT is read from the page
# config ON THE SERVER (never trusted from the client), tenant membership is enforced
# per table (require_table_in_tenant, inside the data layer), and every widget passes
# permissions.is_widget_accessible against the REAL role before it is rendered. What
# the client may supply is only the *view state* (which columns are visible, the
# active filter/sort/search) -- exactly what /api/export/table already accepts, and
# for the same reason: the server owns WHAT the data is, the client owns WHAT THE
# USER IS LOOKING AT.

import datetime as _dt
import json
import logging
from urllib.parse import quote
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .pdf_name_tokens import resolve_name_template, has_tokens
from .observability.swallow import swallow, swallowed   # T1300

from fastapi import APIRouter, Body, Depends, HTTPException, Request
from fastapi.responses import Response

from .collation import locale_from_headers        # T1111: the reader's alphabet, into print
from .deps import get_current_user
from .limits import PDF_USER_SLOTS, PDF_GLOBAL, caller_key   # T2406
from .permissions import interface_namespace
from .pageconfig_schema import normalize_page_config, is_v3
from .pdf_gotenberg import PdfServiceError, html_to_pdf, is_available
from .pdf_limits import PrintError   # T2493
from .pdf_scope import as_int, bind_state   # T2493
from .pdf_render import (build_documents, build_drill_documents, build_record_documents,
                         build_widget_documents)
from .pdf_widget_scope import _find_page_widget, _record_surface_widget   # T1301
from .router_export import _safe_filename
from .router_pageconfig import _path as _page_config_path

router = APIRouter()

_ORIENTATIONS = ('auto', 'portrait', 'landscape')


def _pdf_slot(current=Depends(get_current_user)):
    """T2406: at most PDF_USER_SLOTS exports per person and PDF_GLOBAL at once. Each
    export loads every row and holds a Chromium page in Gotenberg; a dozen clicks
    used to drain the connection pool and the renderer for everybody. Waiting is
    allowed (a slot frees in seconds); past the wait the answer is a clear 503."""
    mine = PDF_USER_SLOTS.open(
        caller_key(current), detail="You already have two exports running. Wait for one to finish.")
    try:
        if not PDF_GLOBAL.acquire(timeout=25):
            raise HTTPException(status_code=503, detail="The PDF service is busy. Try again in a moment.",
                                headers={"Retry-After": "10"})
    except BaseException:
        mine.release()
        raise
    try:
        yield
    finally:
        PDF_GLOBAL.release()
        mine.release()


def _print_locale(request):
    """T1111: the collation locale of the person who pressed Print.

    A print has no Request once Chromium takes over, so the four entry points
    resolve it here and hand it down as a plain string (pdf_render parks it in
    _PRINT_LOCALE for the whole document, the way T803 parks the time zone).
    Without it every printed axis, pivot row and grouped grid falls back to one
    fixed alphabet, which is the ordering bug T1101 fixed on screen only."""
    return locale_from_headers(request.headers.get('x-collation-locale'),
                               request.headers.get('accept-language'))


def _print_tz(request):
    """T2396: the IANA zone of the person who pressed Print ('' = not named, or a name
    this server does not know -- the builders then read the widget states)."""
    name = (request.headers.get('x-time-zone') or '').strip()
    if not name or len(name) > 64:
        return ''
    try:
        ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError, OSError):
        return ''
    return name


def _pdf_export_allowed(current, w, w_state=None):
    """T839: may this role export THIS widget on its own?

    The per-widget export settings are the canonical pdf object (utils/pdfConfig
    PDF_SHAPE), and since T824 that object carries {visibleTo, ownerOnly} -- the
    same two keys every other role gate speaks. So the check is can_access_widget
    against the pdf config itself; no `<op>Perms` sibling, no second vocabulary.

    `w_state` is the widget's state from the request: it names the view on screen,
    the same one the renderer prints (T2460 -- the default view used to answer).

    Read from the ACTIVE view's typeConfig first (settings travel with the view,
    so two views of one widget can export differently), then a flat config. An
    absent or unrestricted pdf object is NOT a denial -- a widget whose designer
    never narrowed the export keeps behaving as it does today.
    """
    from .permissions import can_access_widget, gate_roles
    from .pdf_render import _active_view, widget_config

    env = ((w or {}).get('config') or {}).get('envelope')   # T2717: a linked widget on a record card
    if isinstance(env, dict) and env.get('views') and not w.get('views'):
        w = {**w, 'views': env['views'], 'activeViewId': env.get('activeViewId')}
    for src in ((_active_view(w, w_state if isinstance(w_state, dict) else None) or {}).get('typeConfig'), widget_config(w)):
        pdf = (src or {}).get('pdf') if isinstance(src, dict) else None
        if isinstance(pdf, dict):
            return can_access_widget(gate_roles(current), pdf)   # T1857
    return True


def _require_section_export(current, cfg, section_id, view_id=None):
    """T2426: the export button of a SECTION carries the same {visibleTo, ownerOnly}
    gate as a widget's (section header.pdf, T741). Only /api/pdf/widget asked it, so naming
    the section on /api/pdf/page printed it for any role. 403 for a section whose
    export is shut to the caller's roles; an absent or unrestricted pdf object is
    not a denial."""
    if not section_id:
        return
    from .permissions import can_access_widget, gate_roles
    for v in (cfg.get('views') or []):
        for sec in (v.get('sections') or []) if isinstance(v, dict) else []:
            if isinstance(sec, dict) and str(sec.get('id')) == str(section_id):
                hdr = sec.get('header')
                pdf = hdr.get('pdf') if isinstance(hdr, dict) else None   # header.pdf (T741)
                if isinstance(pdf, dict) and not can_access_widget(gate_roles(current), pdf):
                    raise HTTPException(status_code=403, detail='Export is not available for your role')
                return


def _require_button(current, holder):
    """403 when the export button stored on `holder` (a view, a record toolbar) is
    not for the caller's roles; no pdf object, or an unrestricted one, lets through."""
    pdf = holder.get('pdf') if isinstance(holder, dict) else None
    if isinstance(pdf, dict):
        from .permissions import can_access_widget, gate_roles
        if not can_access_widget(gate_roles(current), pdf):
            raise HTTPException(status_code=403, detail='Export is not available for your role')


def _require_page_export(current, cfg, view_id=None):
    """The whole-page button of the view that is printed (the named one, else the first)."""
    views = [v for v in (cfg.get('views') or []) if isinstance(v, dict)]
    view = next((v for v in views if view_id and str(v.get('id') or v.get('viewId')) == str(view_id)), None)
    _require_button(current, view or (views[0] if views else None))


def _drop_shut_sections(current, cfg):
    """T2460 (R2-15): printing the WHOLE page leaves out a section whose own export is
    shut to the caller -- the same header.pdf gate naming it answers 403 to."""
    from .permissions import can_access_widget, gate_roles
    roles = gate_roles(current)

    def _open(sec):
        hdr = sec.get('header') if isinstance(sec, dict) else None
        pdf = hdr.get('pdf') if isinstance(hdr, dict) else None
        return not isinstance(pdf, dict) or can_access_widget(roles, pdf)
    for v in (cfg.get('views') or []):
        if isinstance(v, dict) and isinstance(v.get('sections'), list):
            v['sections'] = [s for s in v['sections'] if _open(s)]


def _log_states(kind: str, body: dict) -> None:
    """T743 -- one line per export naming the LIVE widget states that arrived.

    The whole contract of this feature is "the client owns what the user is looking
    at, the server owns the data". When a state is missing, nothing breaks loudly:
    the page route prints an honest placeholder, but the RECORD route falls back to
    _synth_linked_state (T306), which rebuilds the widget from its config -- default
    view, no user filter, no chosen tab. That fallback renders beautifully and is
    therefore invisible: the sheet looks right while quietly ignoring the filter the
    user set. This line is how we tell the two apart from the outside.

    Cheap (one INFO per deliberate click) and content-free where it can be: widget
    id, view type, and only the LENGTH of the filter/search, never their values."""
    st = body.get('widgetStates')
    st = st if isinstance(st, dict) else {}
    bits = []
    for wid, s in st.items():
        if not isinstance(s, dict):
            continue
        flt = s.get('filters')
        scope = s.get('scopeRowIds')
        bits.append('%s[%s]%s%s%s' % (
            wid,
            (s.get('viewType') or s.get('kind') or '?'),
            (' f=%d' % len(flt)) if isinstance(flt, str) and flt else '',
            ' q' if (s.get('search') or '') else '',
            (' n=%d' % len(scope)) if isinstance(scope, list) else '',
        ))
    logging.getLogger('uvicorn.error').info(
        'pdf %s: section=%s states=%d %s',
        kind, body.get('sectionId') or '-', len(bits), ' | '.join(sorted(bits)) or '(none)')


def _load_page(page_id: str, current, draft: bool = False, view_id=None) -> dict:
    """Read + normalize the page config server-side (same source the renderer uses).
    interface_namespace gates the draft namespace on can_design, so a non-designer
    asking for draft:true silently gets live."""
    import json
    import os
    # T2426: a page the menu shuts the caller out of does not print either -- the
    # screen route refuses it (page-config 403), and /api/pdf/page, /drill and
    # /widget used to render it for anyone who knew the id.
    from .table_reach import nav_page_blocked, unrestricted
    if nav_page_blocked(current, page_id, unlinked_blocks=True):   # T2426 p.1 decision
        raise HTTPException(status_code=403, detail='This page is not available for your role')
    ns = interface_namespace(current, bool(draft))
    path = _page_config_path(page_id, current.get('tenant_id'), ns)
    if not os.path.exists(path):
        raise HTTPException(status_code=404, detail='Page not found')
    with open(path, encoding='utf-8') as f:
        cfg = normalize_page_config(json.load(f))
    # T2460 (R2-15): the views, sections and widgets the role may not see leave the
    # config here, as they do on the screen route (T2426) -- a viewId of an ownerOnly
    # view used to print its name and headings. Asking for such a view is refused
    # rather than answered with the page's first one.
    if not unrestricted(current):
        from .page_role_strip import strip_blocked_pieces
        from .permissions import gate_roles

        def _view_ids():
            return {str(v.get('id') or v.get('viewId')) for v in (cfg.get('views') or []) if isinstance(v, dict)}
        before = _view_ids()
        cfg = strip_blocked_pieces(cfg, gate_roles(current))
        if view_id and str(view_id) in before - _view_ids():
            raise HTTPException(status_code=403, detail='This view is not available for your role')
    return cfg


def _master_detail_record(cfg, body, current):
    """(row, table_id) of the ONE master-detail cell that has a record selected.

    T763 S4: a page carrying a master-detail always has a record in front of the
    user -- the maintainer's point -- so its export should offer the same field tokens a
    record export does. The row is re-fetched HERE through get_table_data, the
    same call the record route makes: tenant guard and role strip included, so a
    field the caller may not read cannot reach the file name. The client only
    says WHICH row is selected, which it already tells the renderer (T297).

    None unless there is exactly one candidate. Zero means nothing to resolve;
    two or more means {field_x} has no single answer, and printing one customer's
    name on another customer's sheet is worse than falling back to the view name.
    """
    from .router_baserow import get_table_data

    states = body.get('widgetStates') if isinstance(body.get('widgetStates'), dict) else {}
    hits = [(wid, st) for wid, st in states.items()
            if isinstance(st, dict) and st.get('viewType') == 'master_detail'
            and st.get('tableId') is not None and st.get('selectedRowId') is not None]
    if len(hits) != 1:
        return None, None
    wid, st = hits[0]
    # T2493 (R2-72): the table is the widget's own, and the row is asked for on its behalf.
    w = _find_page_widget(cfg, wid)
    st, refused = bind_state(w, st) if w else ({}, 'no such widget')
    tid, rid = as_int(st.get('tableId')), as_int(st.get('selectedRowId'))
    if refused or tid is None or rid is None:
        return None, None
    try:
        resp = get_table_data(table_id=str(tid), limit=1, fields='', filters='', row_id=rid,
                              pageId=body.get('pageId'), widgetId=str(wid), current=current)
        rows = json.loads(resp.body).get('list') or []
    except Exception:                        # noqa: BLE001 -- a file name is never worth a 500
        return swallowed("router_pdf._master_detail_record", (None, None), table_id=tid, row_id=rid)   # T1300: counted, not silent
    return (rows[0] if rows else None), tid


def _inherited_base(body, doc_title):
    """The file name when the designer left the field empty.

    Two things were wrong before. The stem: a SECTION export had its section name
    pushed into body['filename'] by the client, which made it look like an
    explicit name -- so the date was skipped and the export came out as bare
    "Rejestr czasu pracy". And the stamp: the label promised "+ date", which a
    section never got. The client now sends only what the designer typed; the
    inherited stem is picked here, from the section's own name when one section
    is being printed, otherwise from the document title.

    The stamp is a FULL timestamp (the maintainer, 2026-07-31): two exports of the same
    record on the same day are different files, which a date alone cannot say.
    """
    names = body.get('names') if isinstance(body.get('names'), dict) else {}
    stem = ''
    if body.get('sectionId'):
        stem = str(names.get('section') or '').strip()
    if not stem:
        stem = str(doc_title or '').strip()
    stamp = _dt.datetime.now().strftime('%Y-%m-%d_%H-%M')
    return ((stem + '_') if stem else '') + stamp


def _resolve_names(body, row=None, table_id=None, record=None):
    """T763: render the {token} templates a designer put in the title / file name.

    Returns (title, filename), each None when it resolves to nothing -- which the
    callers below already read as "fall back to the inherited name".

    The substitution happens HERE, never in the browser, because it reads the row
    that has already been through the tenant guard and the role strip: a field the
    caller may not see is absent, so it cannot end up in a file name. {record} is
    likewise derived server-side, from the primary field.

    {section} / {view} come from body['names'] -- display strings the client
    already knows (a section header, a view tab). They carry no data access, so
    trusting them widens nothing; everything that touches ROW data is resolved
    from the row above.
    """
    raw_title = body.get('title')
    raw_filename = body.get('filename')
    if not (has_tokens(raw_title) or has_tokens(raw_filename)):
        return raw_title, raw_filename          # no tokens -> untouched, as before

    hint = body.get('names') if isinstance(body.get('names'), dict) else {}
    names = {k: str(v) for k, v in hint.items()
             if k in ('section', 'view', 'widget') and isinstance(v, (str, int, float))}

    # The row is keyed by field NAME, so a field token needs the schema map to get
    # from the stored id to the value. Fetched once, and only when the template
    # actually reaches for a field or the record's name.
    both = (raw_title or '') + (raw_filename or '')
    fmap = None
    if table_id is not None and ('{field_' in both or '{record}' in both):
        from .router_export import _field_map
        try:
            fmap = _field_map(int(table_id))
        except Exception:                        # noqa: BLE001 -- never worth a 500
            fmap = None

    if record is not None and fmap and '{record}' in both:
        from .pdf_render import _record_title
        try:
            names['record'] = _record_title(record, fmap, int(table_id))
        except Exception:                        # noqa: BLE001 -- a name is never worth a 500
            pass

    return (resolve_name_template(raw_title, row=row, fmap=fmap, names=names) or None,
            resolve_name_template(raw_filename, row=row, fmap=fmap, names=names) or None)


def _refusal(exc, body):
    """T2493 (R2-71): the answer to a print that failed. Only sentences written for the
    reader (PrintError, PdfServiceError) go out; anything else is logged and answered in
    general words. "not found" stays a 404, indistinguishable from unseen."""
    if isinstance(exc, PdfServiceError):
        return HTTPException(status_code=502, detail=str(exc))
    if isinstance(exc, PrintError):
        return HTTPException(status_code=404 if 'not found' in str(exc).lower() else 400, detail=str(exc))
    swallow('router_pdf.build', page_id=str(body.get('pageId') or ''), widget_id=str(body.get('widgetId') or ''))
    return HTTPException(status_code=400, detail='This document could not be prepared for print')


@router.post('/api/pdf/page')
def pdf_page(request: Request, body: dict = Body(...), current=Depends(get_current_user), _slot=Depends(_pdf_slot)):
    """Body: {pageId, viewId?, sectionId?, orientation?: auto|portrait|landscape,
    title?, filename?, draft?, widgetStates?: {widgetId: {...}}}  -> application/pdf

    widgetStates carries, per widget, the SAME query payload the widget itself sends
    to its own endpoint (table -> /api/export/table shape, chart -> chart-aggregate
    body, stat -> the aggregate query). Values are never taken from the client: the
    server re-runs each query and re-fetches every row (limit=0), which is the whole
    reason this is not a DOM screenshot -- the virtualized grid only ever holds a
    window of the rows."""
    page_id = body.get('pageId')
    if not page_id:
        raise HTTPException(status_code=400, detail='pageId is required')

    orientation = str(body.get('orientation') or 'auto').lower()
    if orientation not in _ORIENTATIONS:
        orientation = 'auto'

    cfg = _load_page(str(page_id), current, draft=bool(body.get('draft')), view_id=body.get('viewId'))
    if not is_v3(cfg):
        raise HTTPException(status_code=400, detail='This page uses a legacy layout and cannot be printed to PDF')
    if body.get('sectionId'):
        _require_section_export(current, cfg, body.get('sectionId'), body.get('viewId'))   # T2426
    else:
        _require_page_export(current, cfg, body.get('viewId'))
        _drop_shut_sections(current, cfg)                                                  # T2460

    if not is_available():
        raise HTTPException(status_code=503, detail='PDF service is not running — contact the operator')

    _log_states('page', body)

    # T763 S4: field tokens on a page resolve against the master-detail's selected
    # record, when the page has exactly one. Without one, they simply have no value.
    _md_row, _md_tid = _master_detail_record(cfg, body, current)
    doc_title_tpl, filename_tpl = _resolve_names(body, row=_md_row, table_id=_md_tid,
                                                 record=_md_row)

    try:
        index_html, header_html, footer_html, doc_title, auto_landscape = build_documents(
            cfg, str(page_id), current,
            view_id=body.get('viewId'),
            section_id=body.get('sectionId'),
            states=body.get('widgetStates'),
            title=doc_title_tpl,
            colors=body.get('colors', True) is not False,   # T45 S7: reflect on-screen colours
            draft=bool(body.get('draft')),   # T297: master_detail reads its record layout from the SAME ns
            crumb=body.get('breadcrumb'),    # T745: full path in the running header
            locale=_print_locale(request),   # T1111
            tz=_print_tz(request),           # T2396
        )
    # T1426: OverflowError alongside ValueError. A painter does float arithmetic
    # on numbers the browser put in the print state, and an out-of-range one used
    # to escape as a 500 instead of the 400 it is (pdf_map now drops such a
    # coordinate itself; this stays the backstop for every other painter).
    except (ValueError, OverflowError) as exc:
        raise _refusal(exc, body) from exc

    landscape = auto_landscape if orientation == 'auto' else (orientation == 'landscape')

    # T736: the file name is settled BEFORE rendering, so the document's Title can be
    # stamped with the very same string -- viewers show Title, not the saved name.
    base = filename_tpl or _inherited_base(body, doc_title)
    fn = _safe_filename(base, 'pdf')
    try:
        pdf = html_to_pdf(index_html, header_html, footer_html, landscape=landscape,
                          doc_title=fn[:-4] if fn.lower().endswith('.pdf') else fn)
    except (PdfServiceError, PrintError) as exc:
        raise _refusal(exc, body) from exc

    ascii_fn = (fn.encode('ascii', 'ignore').decode().strip()) or 'page.pdf'
    cd = 'attachment; filename="%s"; filename*=UTF-8\'\'%s' % (ascii_fn, quote(fn))
    return Response(content=pdf, media_type='application/pdf',
                    headers={'Content-Disposition': cd})


@router.post('/api/pdf/drill')
def pdf_drill(request: Request, body: dict = Body(...), current=Depends(get_current_user), _slot=Depends(_pdf_slot)):
    """T797 -- one document for a DRILL panel: the spawning stat/chart on top, the
    drill list under it. Body: {pageId, widgetId, tableKey, orientation?, title?,
    filename?, colors?, draft?, breadcrumb?, widgetStates?} -> application/pdf.

    Trust model identical to /api/pdf/page: the spawning widget is read from the
    page config SERVER-side (perm-gated, Print=off honoured), widgetStates only
    carries view state -- the widget's own aggregate query (the page under the
    overlay is still mounted, so its registry entry is live) and the drill grid's
    payload under tableKey (String(tableId): ListPanel's grid registers without a
    widget id). Rows are re-fetched server-side with the role strip."""
    page_id = body.get('pageId')
    widget_id = body.get('widgetId')
    if not page_id or not widget_id:
        raise HTTPException(status_code=400, detail='pageId and widgetId are required')

    orientation = str(body.get('orientation') or 'auto').lower()
    if orientation not in _ORIENTATIONS:
        orientation = 'auto'

    cfg = _load_page(str(page_id), current, draft=bool(body.get('draft')))
    if not is_v3(cfg):
        raise HTTPException(status_code=400, detail='This page uses a legacy layout and cannot be printed to PDF')
    if not is_available():
        raise HTTPException(status_code=503, detail='PDF service is not running — contact the operator')

    _log_states('drill', body)
    doc_title_tpl, filename_tpl = _resolve_names(body)

    try:
        index_html, header_html, footer_html, doc_title, auto_landscape = build_drill_documents(
            cfg, str(page_id), str(widget_id), body.get('tableKey'), current,
            states=body.get('widgetStates'),
            title=doc_title_tpl,
            colors=body.get('colors', True) is not False,
            draft=bool(body.get('draft')),
            crumb=body.get('breadcrumb'),
            locale=_print_locale(request),   # T1111
            tz=_print_tz(request),           # T2396
        )
    except (ValueError, OverflowError) as exc:
        raise _refusal(exc, body) from exc

    landscape = auto_landscape if orientation == 'auto' else (orientation == 'landscape')

    base = filename_tpl or _inherited_base(body, doc_title)
    fn = _safe_filename(base, 'pdf')
    try:
        pdf = html_to_pdf(index_html, header_html, footer_html, landscape=landscape,
                          doc_title=fn[:-4] if fn.lower().endswith('.pdf') else fn)
    except (PdfServiceError, PrintError) as exc:
        raise _refusal(exc, body) from exc

    ascii_fn = (fn.encode('ascii', 'ignore').decode().strip()) or 'drill.pdf'
    cd = 'attachment; filename="%s"; filename*=UTF-8\'\'%s' % (ascii_fn, quote(fn))
    return Response(content=pdf, media_type='application/pdf',
                    headers={'Content-Disposition': cd})


@router.post('/api/pdf/widget')
def pdf_widget(request: Request, body: dict = Body(...), current=Depends(get_current_user), _slot=Depends(_pdf_slot)):
    """T839 -- ONE widget of a page, printed alone. Body: {pageId, widgetId,
    orientation?, title?, filename?, names?, colors?, draft?, breadcrumb?,
    widgetStates?} -> application/pdf.

    The scope /api/pdf/page could not express: a table sharing a section with other
    widgets. Same trust model as the page and drill routes -- the widget is read
    from the page config SERVER-side, gated against the real role, Print=off
    honoured -- and the same renderer, so this export and the same table inside a
    page print are one paint, not two.
    """
    page_id = body.get('pageId')
    widget_id = body.get('widgetId')
    if not page_id or not widget_id:
        raise HTTPException(status_code=400, detail='pageId and widgetId are required')

    orientation = str(body.get('orientation') or 'auto').lower()
    if orientation not in _ORIENTATIONS:
        orientation = 'auto'

    cfg = _load_page(str(page_id), current, draft=bool(body.get('draft')))
    if not is_v3(cfg):
        raise HTTPException(status_code=400, detail='This page uses a legacy layout and cannot be printed to PDF')
    if not is_available():
        raise HTTPException(status_code=503, detail='PDF service is not running — contact the operator')

    _log_states('widget', body)
    doc_title_tpl, filename_tpl = _resolve_names(body)

    # T838/T839: the export BUTTON carries a role gate (pdf.visibleTo / ownerOnly,
    # T824), and a gate that lives only in the UI is an affordance that reads as a
    # permission without being one. Mirror it here, against the REAL role, before
    # a single row is fetched. The perms ARE the pdf config object -- can_access_widget
    # speaks exactly that {visibleTo, ownerOnly} shape -- so there is no second
    # vocabulary to keep in step.
    # T1275: on the RECORD surface the pair (pageId, widgetId) names the HOST page
    # and a widget that page has never contained, so this lookup misses by
    # construction -- the widget comes from record_layouts/<recordTableId>.json
    # instead. Resolve it the same way for the gate as the renderer does, so the
    # export gate keeps covering both surfaces rather than falling open on one.
    _rec_tid = body.get('recordTableId')
    _w = _find_page_widget(cfg, str(widget_id))
    if _w is None and _rec_tid is not None:
        _w = _record_surface_widget(current, _rec_tid, str(widget_id), bool(body.get('draft')))
    _states = body.get('widgetStates') if isinstance(body.get('widgetStates'), dict) else {}
    if _w is not None and not _pdf_export_allowed(current, _w, _states.get(str(widget_id))):
        raise HTTPException(status_code=403,
                            detail='Your role is not allowed to export this widget')

    try:
        index_html, header_html, footer_html, doc_title, auto_landscape = build_widget_documents(
            cfg, str(page_id), str(widget_id), current,
            states=body.get('widgetStates'),
            title=doc_title_tpl,
            colors=body.get('colors', True) is not False,
            draft=bool(body.get('draft')),
            crumb=body.get('breadcrumb'),
            locale=_print_locale(request),   # T1111
            tz=_print_tz(request),           # T2396
            record_table_id=_rec_tid,        # T1275
        )
    except (ValueError, OverflowError) as exc:
        raise _refusal(exc, body) from exc

    landscape = auto_landscape if orientation == 'auto' else (orientation == 'landscape')

    base = filename_tpl or _inherited_base(body, doc_title)
    fn = _safe_filename(base, 'pdf')
    try:
        pdf = html_to_pdf(index_html, header_html, footer_html, landscape=landscape,
                          doc_title=fn[:-4] if fn.lower().endswith('.pdf') else fn)
    except (PdfServiceError, PrintError) as exc:
        raise _refusal(exc, body) from exc

    ascii_fn = (fn.encode('ascii', 'ignore').decode().strip()) or 'export.pdf'
    cd = 'attachment; filename="%s"; filename*=UTF-8\'\'%s' % (ascii_fn, quote(fn))
    return Response(content=pdf, media_type='application/pdf',
                    headers={'Content-Disposition': cd})


def _load_record_layout(table_id, layout_id, current, draft: bool = False) -> dict:
    """Read the record layout SERVER-SIDE (never trusted from the client) -- same
    source and same tenant guard router_actions uses for record-layout buttons."""
    import json
    import os
    from .recordlayout_schema import normalize_record_layouts
    from .tenant_context import require_table_in_tenant
    from .tenant_paths import record_layouts_dir

    try:
        tid = int(table_id)
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail='Invalid tableId')
    require_table_in_tenant(tid, current.get('tenant_id'))        # 404 cross-tenant

    ns = interface_namespace(current, bool(draft))                # draft gated on can_design
    path = os.path.join(record_layouts_dir(current.get('tenant_id'), ns), '%d.json' % tid)
    if not os.path.exists(path):
        raise HTTPException(status_code=404, detail='This table has no record layout')
    with open(path, encoding='utf-8') as f:
        cfg = normalize_record_layouts(json.load(f), tid)

    layouts = [l for l in (cfg.get('layouts') or []) if isinstance(l, dict)]
    if not layouts:
        raise HTTPException(status_code=404, detail='This table has no record layout')
    # T931: print mirror of T927 -- an export names the layout it is printing or
    # it does not print. The old tail (default, then first) meant a caller that
    # sent no layoutId got SOME layout on paper, and a document that leaves the
    # system reading like the right one is worse than no document at all. Every
    # record-mode caller sits inside a layout already (RecordLayoutModal, a
    # section header), so it always carries the id it is showing.
    if not layout_id:
        raise HTTPException(status_code=404, detail='No record layout selected for this export')
    found = next((l for l in layouts if l.get('layoutId') == layout_id), None)
    if not found:
        raise HTTPException(status_code=404, detail='Record layout not found')
    return tid, found


@router.post('/api/pdf/record')
def pdf_record(request: Request, body: dict = Body(...), current=Depends(get_current_user), _slot=Depends(_pdf_slot)):
    """Body: {tableId, rowId, layoutId?, viewId?, sectionId?, orientation?, title?, filename?,
    draft?, widgetStates?}  -> application/pdf   (T45 S5)

    The other print root: one ROW through its record layout, instead of a page through
    its view. Trust model unchanged -- the layout comes off disk, the row comes from
    get_table_data (which applies the tenant guard and strips fields the real role may
    not read, so a gated field simply never reaches the paper), and the client may only
    describe what it is LOOKING AT (the linked grids' view state).
    """
    from .router_baserow import get_table_data

    table_id, row_id = body.get('tableId'), body.get('rowId')
    if table_id is None or row_id is None:
        raise HTTPException(status_code=400, detail='tableId and rowId are required')
    try:
        row_id = int(row_id)
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail='Invalid rowId')

    orientation = str(body.get('orientation') or 'auto').lower()
    if orientation not in _ORIENTATIONS:
        orientation = 'auto'

    tid, layout = _load_record_layout(table_id, body.get('layoutId'), current, bool(body.get('draft')))
    if body.get('sectionId'):
        _require_section_export(current, {'views': [layout]}, body.get('sectionId'))
    else:
        _require_button(current, layout.get('toolbarConfig'))

    if not is_available():
        raise HTTPException(status_code=503, detail='PDF service is not running — contact the operator')

    # The row itself: same call the record detail makes. limit=1 + row_id -> one row,
    # role-stripped, fields resolved. A row the caller may not see comes back empty.
    resp = get_table_data(table_id=str(tid), limit=1, fields='', filters='', row_id=row_id,
                          pageId=None, widgetId=None, current=current)
    rows = json.loads(resp.body).get('list') or []
    if not rows:
        raise HTTPException(status_code=404, detail='Record not found')

    _log_states('record', body)

    # T763: {field_...} / {today:YYYY} / {record} in the title and the file name.
    # Resolved against rows[0] -- already tenant-guarded and role-stripped above.
    doc_title_tpl, filename_tpl = _resolve_names(body, row=rows[0], table_id=tid, record=rows[0])

    try:
        index_html, header_html, footer_html, doc_title, auto_landscape = build_record_documents(
            layout, tid, row_id, rows[0], current,
            states=body.get('widgetStates'),
            section_id=body.get('sectionId'),
            title=doc_title_tpl,
            colors=body.get('colors', True) is not False,   # T45 S7
            # T315: None = default (header on a whole-record print, off for one
            # section); an explicit true/false from the caller wins.
            include_header=(None if body.get('includeHeader') is None
                            else bool(body.get('includeHeader'))),
            crumb=body.get('breadcrumb'),    # T745
            locale=_print_locale(request),   # T1111
            tz=_print_tz(request),           # T2396
            view_id=body.get('viewId'),      # T684: the tab on screen; absent = every tab
        )
    except (ValueError, OverflowError) as exc:
        raise _refusal(exc, body) from exc

    landscape = auto_landscape if orientation == 'auto' else (orientation == 'landscape')
    # T736: same as the page route -- name the file first, then stamp that name as
    # the document Title, which is what a PDF viewer puts in its header/tab.
    base = filename_tpl or _inherited_base(body, doc_title)
    fn = _safe_filename(base, 'pdf')
    try:
        pdf = html_to_pdf(index_html, header_html, footer_html, landscape=landscape,
                          doc_title=fn[:-4] if fn.lower().endswith('.pdf') else fn)
    except (PdfServiceError, PrintError) as exc:
        raise _refusal(exc, body) from exc

    ascii_fn = (fn.encode('ascii', 'ignore').decode().strip()) or 'record.pdf'
    cd = 'attachment; filename="%s"; filename*=UTF-8\'\'%s' % (ascii_fn, quote(fn))
    return Response(content=pdf, media_type='application/pdf',
                    headers={'Content-Disposition': cd})
