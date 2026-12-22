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
from .pdf_common import widget_id_of


def _find_page_widget(page_cfg, widget_id):
    """The spawning widget, wherever the page keeps it: enveloped in a section's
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
            body = sec.get('body') or {}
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
                        return w
    return None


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

    ns = interface_namespace(current, bool(draft)) if draft else None
    ws = record_layout_widgets((current or {}).get('tenant_id'), record_table_id, widget_id, ns)
    if not ws:
        return None
    if not is_record_widget_accessible(current, table_id=record_table_id,
                                       record_widget_id=widget_id, draft=1 if draft else 0):
        return None
    return ws[0]
