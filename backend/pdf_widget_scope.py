# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/pdf_widget_scope.py -- T1301 (seam out of pdf_render.py)
# ----------------------------------------------------------------------------
# WHO IS THE WIDGET BEHIND A PRINT that is not a whole page? The drill root
# (T797: "the widget you clicked, plus the list it opened") and the widget root
# (T839 /widget, T1275 record-surface widgets) both start by resolving ONE widget
# from an id -- on a page config, or on the record surface with the record
# twin of is_widget_accessible. That resolution reads nothing from the paint
# code, so it lives here and pdf_render / router_pdf import it. Moved out when
# pdf_render.py crossed its size cap (deb08fe2); this block was the newest
# growth and the cleanest cut -- the same policy that carved charts, images,
# views and record out of the 3180-line original (T1179).
import json
import os

from fastapi import HTTPException

from .observability.swallow import swallowed
from .pdf_common import widget_config, widget_id_of
from .pdf_conditions import _page_section_visible
from .pdf_limits import PrintError
from .recordlayout_schema import normalize_record_layouts
from .tenant_context import require_table_in_tenant
from .tenant_paths import NS_LIVE, record_layouts_dir


def _find_page_section(page_cfg, widget_id):
    """(widget, its section), wherever the page keeps it: enveloped in a section's
    body.layout, as a full_bleed body.widget, or in the legacy sec['widgets']
    shape. Searched across ALL views -- a widget id is unique on the page, and the
    drill does not know (or care) which view tab was active."""
    want = str(widget_id)
    for view in (page_cfg.get('views') or []):
        if not isinstance(view, dict):
            continue
        for sec in (view.get('sections') or []):
            if not isinstance(sec, dict):
                continue
            body = sec.get('body') if isinstance(sec.get('body'), dict) else {}
            pools = []
            if isinstance(body.get('layout'), list):
                pools.append(body['layout'])
            if isinstance(body.get('widget'), dict):
                pools.append([body['widget']])
            if isinstance(sec.get('widgets'), list):
                pools.append(sec['widgets'])
            for pool in pools:
                for w in pool:
                    if isinstance(w, dict) and widget_id_of(w) == want:
                        return w, sec
    return None, None


def _find_page_widget(page_cfg, widget_id):
    return _find_page_section(page_cfg, widget_id)[0]


def _own_pdf_switch(w):
    """Did the designer switch on the PDF button of THIS widget, in any of its views?"""
    sources = [v.get('typeConfig') for v in ((w or {}).get('views') or (((w or {}).get('config') or {}).get('envelope') or {}).get('views') or [])
               if isinstance(v, dict)] + [widget_config(w)]
    pdfs = [s.get('pdf') for s in sources if isinstance(s, dict)]
    return any(isinstance(p, dict) and p.get('enabled') is True for p in pdfs)


def require_section_prints(page_cfg, widget_id, current, page_id, own_switch=False):
    """T2493 (R2-76): a widget goes on paper only when its SECTION does. The page print
    skips a section with Print off and one its own condition hides; naming a widget of
    such a section printed it all the same.

    A condition hides the section from the screen, so nothing of it prints. Print off only
    keeps the section out of the page document: a control switched on by itself (the
    widget's own PDF button; `own_switch`: the drill list has its own setting) still works."""
    w, sec = _find_page_section(page_cfg, widget_id)
    header = (sec or {}).get('header')
    header = header if isinstance(header, dict) else {}
    if header.get('print') is False and not own_switch and not _own_pdf_switch(w):
        raise PrintError('This section is excluded from print / PDF')
    if not _page_section_visible(header, current, page_id, (sec or {}).get('id')):
        raise PrintError('Widget not found on this page')     # the screen does not show it either


def drill_leads_to(current, w, table_id):
    """T2493 (R2-65): may the drill list of widget `w` show table `table_id`? A table the
    widget reads, or one its record card leads to through a link field the role may see --
    the rule the Excel export of the same list has (widget_context.require_host_leads_to),
    asked here for every caller, the owner included: this is about WHAT the document is."""
    from .table_reach import _link_hop, gate_roles
    from .widget_context import reads_table, tables_read
    if table_id is None:
        return False
    if reads_table(w, table_id):
        return True
    base = tables_read(w)
    return bool(base) and table_id in _link_hop(base, gate_roles(current), (current or {}).get('tenant_id'))


def _card_section_prints(current, table_id, widget_id, ns):
    """Does at least one card section holding the widget go on paper? The same id may
    stand in several layouts and the request names none; a header-canvas widget has no
    section and prints."""
    path = os.path.join(record_layouts_dir((current or {}).get('tenant_id'), ns or NS_LIVE), '%d.json' % table_id)
    try:
        with open(path, encoding='utf-8') as f:
            cfg = normalize_record_layouts(json.load(f), table_id)
    except (OSError, ValueError):
        return swallowed('pdf_widget_scope._card_section_prints', False, table_id=table_id)
    prints = []
    for layout in (cfg.get('layouts') or []):
        for sec in ((layout.get('sections') or []) if isinstance(layout, dict) else []):
            body = sec.get('body') if isinstance(sec, dict) else None
            if str(widget_id) in ((body or {}).get('widgets') or {}):
                prints.append((sec.get('header') or {}).get('print') is not False)
    return any(prints) or not prints


def _record_surface_widget(current, record_table_id, widget_id, draft=False):
    """T1275: the widget behind a widget-scope export that lives on the RECORD
    surface -- or None when nothing resolves.

    Same resolution the write routes use (T1243): no layoutId is taken from the
    client, so the widget id alone decides which layouts answer, and the access
    gate is the record twin of is_widget_accessible. Returns the FIRST layout's
    copy for rendering (they share the id, hence the config), while the gate has
    already consulted every one of them and denies if any denies.
    """
    from .permissions import interface_namespace
    from .recordlayout_perms import is_record_widget_accessible, record_layout_widgets

    try:                                      # T2493 (R2-76): a number, and a table of this tenant
        record_table_id = int(record_table_id)
        require_table_in_tenant(record_table_id, (current or {}).get('tenant_id'))
    except (TypeError, ValueError, OverflowError, HTTPException):
        return None                           # the caller answers "not found", as for an id nobody has
    ns = interface_namespace(current, bool(draft)) if draft else None
    ws = record_layout_widgets((current or {}).get('tenant_id'), record_table_id, widget_id, ns)
    if not ws:
        return None
    if not is_record_widget_accessible(current, table_id=record_table_id,
                                       record_widget_id=widget_id, draft=1 if draft else 0):
        return None
    if not _own_pdf_switch(ws[0]) and not _card_section_prints(current, record_table_id, widget_id, ns):
        raise PrintError('This section is excluded from print / PDF')     # T2493 (R2-76)
    return ws[0]
