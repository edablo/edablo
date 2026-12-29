# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/recordlayout_perms.py  (T44 / T1179 S3)
# Permissions for RECORD layouts: which layout/form a request may see, whether a
# widget inside one is reachable for the caller's real roles, and the strip that
# removes what a role must not receive before the layout leaves the server.
#
# Split out of permissions.py (T1179 S3). `strip_record_layouts_for_role` is the
# reason this half is worth naming: it is the choke point where a layout stops
# being "what the designer built" and becomes "what THIS role is allowed to see",
# and it deep-copies rather than mutating, because the config it is handed is a
# cached object shared with every other request (T1141 S9).
import os
import json
import copy   # T1141 S9: strip_record_layouts_for_role must not mutate a cached config

from .observability.swallow import swallow

from .tenant_paths import NS_LIVE
from .recordlayout_views import drop_emptied_views   # T684
   # T1141: the v3 section cascade

from .permissions_common import (
    gate_roles, can_access_widget, _widget_perms, interface_namespace,
)

def _layouts_in_scope(layouts, layout_id):
    """T937: which record layouts a lookup keyed by widget id may read.

    An explicit layoutId means THAT layout and nothing else -- naming one that no
    longer exists resolves to nothing rather than to a stand-in, the same rule the
    screen (T913/T927) and the print path (T931) already follow. With no layoutId
    the caller named none, so the widget id itself decides: since T936 a widget id
    belongs to exactly one layout, and any pre-T936 twins are ALL returned so the
    caller can combine them the narrowing way instead of taking whichever the old
    `default || layouts[0]` ladder happened to reach first. That ladder was
    fail-open twice over: it could read a twin's config, and -- once ids became
    unique -- a layout without the widget at all, which reads as "no restriction".
    """
    if layout_id:
        found = next((l for l in layouts if l.get('layoutId') == layout_id), None)
        return [found] if found else []
    return [l for l in layouts if isinstance(l, dict)]

def _forms_in_scope(forms, form_id):
    """T948: the create-form twin of _layouts_in_scope, same rule. An explicit
    formId means THAT form and nothing else (naming one that no longer exists
    resolves to nothing, never to a stand-in); with no formId every form is
    returned so the caller can AND-combine them -- a local layer may only
    narrow, so combining can never widen the candidate list."""
    if form_id:
        found = next((f for f in forms if isinstance(f, dict) and f.get('formId') == form_id), None)
        return [found] if found else []
    return [f for f in forms if isinstance(f, dict)]

def record_layout_widgets(tenant_id, table_id, widget_id, namespace=None, section_headers=False):
    """T1243: EVERY widget with this grid key in the record layouts of `table_id`.

    The op gate on the record surface reads its allowlist from here, and the list
    is deliberately plural. `_layouts_in_scope` accepts a layoutId and returns just
    that one, but this caller does NOT take one from the client on purpose: a
    layout id is a free-text hint, so honouring it would let a request pick which
    layout answers -- permission shopping, on the one axis where the client must
    not choose. With none named the widget id decides, every layout carrying it is
    returned, and the caller denies if ANY of them denies (T937's rule, same
    polarity).

    Returns [] for anything unreadable -- a missing file, a broken JSON, a table
    id that is not a number. The caller must treat [] as "no record context", NOT
    as "nothing forbids it": today that means falling through to the behaviour
    this surface has always had.
    """
    try:
        tid = int(table_id)
    except (TypeError, ValueError):
        return []
    try:
        from .tenant_paths import record_layouts_dir
        from .recordlayout_schema import normalize_record_layouts
    except Exception:   # silent-ok: no layout machinery -> no record context (pre-T1243 behaviour); [] cannot widen a gate
        return []   # deny-ok: no widget is found, and the gates refuse an id found nowhere
    path = os.path.join(record_layouts_dir(tenant_id, namespace or NS_LIVE), '%d.json' % tid)
    if not os.path.exists(path):
        return []
    try:
        with open(path, encoding='utf-8') as f:
            cfg = normalize_record_layouts(json.load(f), tid)
    except Exception:   # silent-ok: an unreadable layout answers "no context", never "nothing forbids it"
        return []   # deny-ok: no widget is found, and the gates refuse an id found nowhere (T2444)
    out = []
    for layout in _layouts_in_scope(cfg.get('layouts') or [], None):
        w = _record_layout_widget(layout, widget_id)
        if not isinstance(w, dict) and section_headers:
            w = _record_layout_section_header(layout, widget_id)   # T1958: op gate only
        if isinstance(w, dict):
            out.append(w)
    return out


def _record_layout_section_header(layout, section_id):
    """T1958: a SECTION HEADER of a record layout, by the section's own id.

    An action button on a section header writes with the SECTION id as its
    widget id -- the same id /api/actions/run already resolves the button by
    (router_actions._in_layout). _record_layout_widget walks section BODIES and
    can never match a section id, so the op gate resolved nothing and refused
    every write such a button made: "Delete record" on an order card's task
    section answered 403 on LIVE (2026-10-21). The page side has the same split
    and the same fallback (permissions_common._find_section_by_id, T1144).

    Returned as {'config': header, '_section_header': True}. A header carries no
    `<op>Perms`; _require_widget_op therefore judges it by what its BUTTONS do
    (permissions.header_op_granted, T2147) rather than as a widget whose
    designer never narrowed the operation. Kept OUT of _record_layout_widget on
    purpose: that one also serves link filters and AI-suggest scopes, which have
    no business answering for a section header -- and record_layout_widgets
    returns it only with section_headers=True (resolve_op_context, the write op
    gate), so the widget-scope PDF (pdf_widget_scope) never gets a header to
    render as if it were a widget."""
    if not isinstance(layout, dict) or section_id is None:
        return None
    sid = str(section_id)
    for sec in (layout.get('sections') or []):
        if isinstance(sec, dict) and str(sec.get('id') or '') == sid:
            hdr = sec.get('header')
            # T2147 (S-15): marked, so the op gate can tell a header from a
            # widget and ask what the header's BUTTONS do (header_op_granted)
            # instead of reading its absent `<op>Perms` as "everything".
            return {'config': hdr if isinstance(hdr, dict) else {}, '_section_header': True}
    return None


def _record_layout_widget(layout, widget_id):
    """One widget out of a record layout, by its grid key. T44 moved widgets into
    sections[].body.widgets and the normalizer POPS the flat top-level map, so a
    lookup reading only layout['widgets'] can never see a modern layout -- it
    silently answered "no config" for every sections-mode record surface."""
    if not isinstance(layout, dict) or widget_id is None:
        return None
    key = str(widget_id)
    for zone in (layout.get('widgets'), layout.get('headerWidgets')):
        if isinstance(zone, dict) and isinstance(zone.get(key), dict):
            return zone[key]
    for sec in (layout.get('sections') or []):
        body = sec.get('body') if isinstance(sec, dict) else None
        ws = body.get('widgets') if isinstance(body, dict) else None
        if isinstance(ws, dict) and isinstance(ws.get(key), dict):
            return ws[key]
    return None

def _record_layout_section_perms(layout, widget_id):
    """T1141 S7: the {visibleTo, ownerOnly} of the SECTION holding widget_id in a
    record layout, or None when the widget sits outside any section (flat
    `widgets` / `headerWidgets` zones) or the section carries no allowlist.

    The keys live DIRECTLY on the section header dict, not under a `config` --
    the same shape occurrences.py already reads for the F8 cascade -- so this
    does not go through _widget_perms."""
    if not isinstance(layout, dict) or widget_id is None:
        return None
    key = str(widget_id)
    for sec in (layout.get('sections') or []):
        if not isinstance(sec, dict):
            continue
        body = sec.get('body') if isinstance(sec.get('body'), dict) else None
        ws = body.get('widgets') if isinstance(body, dict) else None
        if not (isinstance(ws, dict) and key in ws):
            continue
        hdr = sec.get('header')
        if not isinstance(hdr, dict):
            return None
        return {k: hdr[k] for k in ('ownerOnly', 'visibleTo') if k in hdr}
    return None

def is_record_widget_accessible(current, table_id=None, layout_id=None,
                                record_widget_id=None, draft=0):
    """T1141 S7: the record-layout twin of is_widget_accessible.

    Until this existed, a record layout's Access chips gated NOTHING on the
    server. is_widget_accessible resolves a widget out of a PAGE config by
    pageId, and a record-layout widget is not in one -- so the only enforcement
    on that surface was RecordDetailBody filtering sections in the browser
    (canSeeByPerms), i.e. a render filter wearing the clothes of a permission.
    The table-global field_meta.roleAccess was the one real floor, and it
    answers a different question (which FIELD, not which WIDGET).

    Two allowlists compose, either able to deny on its own: the widget's own
    perms and its SECTION's (the record twin of the F8 cascade). A page-level
    layer does not belong here -- a record layout is mounted BY a page widget,
    and that host widget is already gated by is_widget_accessible on its own
    pageId/widgetId, so the page arm of the chain is enforced one level up.

    Polarity is fail-OPEN, deliberately matching is_widget_accessible rather
    than the fail-closed enable-bit gates (ai_suggest_enabled_for_request):
    absent context, an unreadable layout file or a widget id that resolves to
    nothing all allow, because this answers "is this role SHUT OUT" and an
    unanswerable question is not a restriction. The floor under it stays
    field_role_blocked_cols, which is fail-open in the same way and is what
    actually keeps a restricted FIELD out of the payload.

    T937 scope rule, inherited from _layouts_in_scope: an explicit layout_id
    means that layout alone; with none, every layout carrying the widget id is
    consulted and ANY denial denies. That is the narrowing direction, which is
    the correct one for a RESTRICTION -- the opposite ("first hit wins") would
    let a permissive twin answer for a request that named none.
    """
    if not record_widget_id or table_id is None:
        return True
    roles = gate_roles(current)   # T1857
    if 'owner' in roles:
        return True
    try:
        tid = int(table_id)
    except (TypeError, ValueError):
        return False          # T2444: a table id that is not one admits nothing
    from .tenant_paths import record_layouts_dir
    from .recordlayout_schema import normalize_record_layouts
    tenant_id = (current or {}).get('tenant_id')
    # Same namespace rule as _link_filter_local (T949): the designer edits the
    # draft, and interface_namespace is the gate -- a non-designer sending
    # draft=1 still resolves against live, so this cannot be widened by a query
    # param. A restriction added in the draft therefore bites in the designer's
    # own preview instead of only after Publish.
    ns = interface_namespace(current, draft) if draft else NS_LIVE
    path = os.path.join(record_layouts_dir(tenant_id, ns), '%d.json' % tid)
    if not os.path.exists(path):
        return True
    try:
        with open(path, encoding='utf-8') as f:
            cfg = normalize_record_layouts(json.load(f), tid)
    except Exception as exc:
        # T1340: this function answers "may this role run this operation on this
        # record widget", and `True` is the permissive answer. os.path.exists said
        # the layout file is THERE (its absence returned True two lines up, which is
        # correct -- no layout means no widget-level restriction to apply), so this
        # branch is a corrupt or unreadable layout being read as "everything is
        # allowed". Fail closed and say why; a record operation refused because we
        # cannot read its rules is recoverable, one performed because of it is not.
        swallow('recordlayout_perms.layout_unreadable',
                table_id=tid, widget_id=record_widget_id, error=type(exc).__name__)
        return False
    for layout in _layouts_in_scope(cfg.get('layouts') or [], layout_id):
        w = _record_layout_widget(layout, record_widget_id)
        if w is None:
            continue
        if not can_access_widget(roles, _widget_perms(w)):
            return False
        sec = _record_layout_section_perms(layout, record_widget_id)
        if sec is not None and not can_access_widget(roles, sec):
            return False
    return True

def _strip_widget_zone(container, widgets_key, grid_key, roles):
    """T1141 S9: drop the widgets in one zone the caller may not see, AND the grid
    entries that place them. Both halves or neither -- a widget removed from
    `widgets` while its `grid` entry survives leaves a sized hole on the canvas,
    which reads as a broken layout rather than a hidden one."""
    ws = container.get(widgets_key)
    if not isinstance(ws, dict):
        return
    dropped = set()
    for wid, w in list(ws.items()):
        if not can_access_widget(roles, _widget_perms(w)):
            dropped.add(str(wid))
            ws.pop(wid, None)
    if not dropped:
        return
    grid = container.get(grid_key)
    if isinstance(grid, list):
        container[grid_key] = [g for g in grid
                               if not (isinstance(g, dict) and str(g.get('i')) in dropped)]

def strip_record_layouts_for_role(cfg, current):
    """T1141 S9: remove from a record-layout payload every section and widget the
    caller's roles are not allowed to see, BEFORE it leaves the server.

    This is the record-side mirror of what router_pageconfig has always done for
    pages, and it is the difference between a render filter and a permission.
    Before this, /api/record-layouts returned every section and widget to every
    authenticated caller and the browser tidied the view (RecordDetailBody's
    canSeeByPerms) -- so the allowlist was advice, and anyone reading the
    response saw what it was meant to hide.

    Stripping HERE rather than gating each data request is deliberate. A widget
    the client never receives is a widget it never renders and never fetches
    data for, so one cut at the source covers every downstream path at once --
    including the ones that carry no widget context to gate on (the main row
    read goes out under the HOST page widget's ids, which say nothing about
    which record-layout widget wanted the row).

    Two things this is NOT:
    - It is not per-FIELD secrecy. field_meta.roleAccess still does that, on
      every read path, and stays the floor under this.
    - It is not applied to a DESIGNER. Someone editing the layout has to receive
      the sections and widgets they are restricting, or the act of restricting
      one would delete it from their own canvas on the next load. Owners pass
      can_access_widget unconditionally anyway; this keeps a non-owner designer
      working too. View-As is unaffected: it is a client-side preview by a
      designer, who receives the full payload and filters it locally.

    Returns a DEEP COPY when it changes anything -- the caller's cfg may be a
    normalized structure someone else is holding."""
    if not isinstance(cfg, dict):
        return cfg
    roles = gate_roles(current)   # T1857
    if 'owner' in roles:
        return cfg
    out = copy.deepcopy(cfg)
    for layout in (out.get('layouts') or []):
        if not isinstance(layout, dict):
            continue
        secs = layout.get('sections')
        if isinstance(secs, list):
            kept = []
            for sec in secs:
                if not isinstance(sec, dict):
                    continue
                hdr = sec.get('header') if isinstance(sec.get('header'), dict) else {}
                sec_perms = {k: hdr[k] for k in ('ownerOnly', 'visibleTo') if k in hdr}
                if not can_access_widget(roles, sec_perms):
                    continue          # section goes whole, widgets with it
                body = sec.get('body')
                if isinstance(body, dict):
                    _strip_widget_zone(body, 'widgets', 'grid', roles)
                kept.append(sec)
            layout['sections'] = kept
            drop_emptied_views(layout, secs)   # T684: nor the name of a tab left with nothing
        # Flat zones: legacy grid-mode layouts and the modal header bar.
        _strip_widget_zone(layout, 'widgets', 'grid', roles)
        _strip_widget_zone(layout, 'headerWidgets', 'headerGrid', roles)
    return out

def strip_record_forms_for_role(cfg, current, table_id):
    """T2692: the forms of a table as this caller is shown them -- the sections and
    widgets of their role (strip_record_layouts_for_role), no widget built on a
    field hidden from them, and no `alsoSet` (the server applies it at submit).
    Like the cards, not applied to a designer: the caller decides that."""
    from .permissions_fields import field_role_blocked_cols
    if not isinstance(cfg, dict) or 'owner' in gate_roles(current):
        return cfg
    forms = strip_record_layouts_for_role({'layouts': cfg.get('forms') or []}, current)['layouts']
    blocked = field_role_blocked_cols(table_id, gate_roles(current), (current or {}).get('tenant_id'))
    for form in forms:
        if not isinstance(form, dict):
            continue
        form.pop('alsoSet', None)
        if not blocked:
            continue
        zones = [(s['body'], 'widgets', 'grid') for s in form.get('sections') or []
                 if isinstance(s, dict) and isinstance(s.get('body'), dict)]
        zones += [(form, 'widgets', 'grid'), (form, 'headerWidgets', 'headerGrid')]
        for box, widgets_key, grid_key in zones:
            ws = box.get(widgets_key)
            if not isinstance(ws, dict):
                continue
            gone = {str(wid) for wid, w in ws.items() if isinstance(w, dict)
                    and str((w.get('config') or {}).get('fieldId') or '') in blocked}
            if not gone:
                continue
            box[widgets_key] = {k: w for k, w in ws.items() if str(k) not in gone}
            if isinstance(box.get(grid_key), list):
                box[grid_key] = [g for g in box[grid_key]
                                 if not (isinstance(g, dict) and str(g.get('i')) in gone)]
    return dict(cfg, forms=forms)


def unshown_form_fields(form, current, table_id):
    """T2697: the field ids of `form` that this caller is not shown anywhere on it.
    Their "required" cannot be asked of the person; the write gates are not this."""
    from .permissions_common import can_design
    if can_design(current):
        return set()

    def ids(f):
        boxes = [s.get('body') or {} for s in f.get('sections') or [] if isinstance(s, dict)] or [f]
        return {str((w.get('config') or {}).get('fieldId') or '')
                for box in boxes for w in (box.get('widgets') or {}).values() if isinstance(w, dict)}
    shown = strip_record_forms_for_role({'forms': [form]}, current, table_id)['forms']
    return ids(form) - (ids(shown[0]) if shown else set())


def matched_row_reply(row, table_id, current):
    """T2692: the answer about a record a form matched and updated: on a table no
    page of the caller shows, its id, not the record."""
    from .table_reach import reachable_tables
    reach = reachable_tables(current)
    if reach is None or table_id in reach or not isinstance(row, dict):
        return row
    return {k: row[k] for k in ('id', 'Id') if k in row}
