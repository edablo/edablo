# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/add_form_only.py -- T2681: where a list offers only "Create record" (a form), a record
# is added through that form (/api/record-forms/{t}/submit), which applies the form's rules.
"""Judged on the blank-row route alone. Left as before: a request naming no widget (an access
token), an owner or a designer as themselves, a table with no designed form, and a widget with
any view that may add a blank row."""
import os

from fastapi import HTTPException

from .add_targets import resolve_add_actions
from .permissions import resolve_op_context, widget_op_allowed
from .permissions_common import gate_namespace, read_config_or_refuse
from .recordlayout_schema import normalize_record_forms

# view types whose add controls follow utils/addActions.js (the same rule add_targets mirrors)
_ADD_TYPES = ("table", "list", "listview", "calendar", "timeline")


def _views(w):
    """[(view id, view type, add settings)] of one widget, however it keeps them."""
    cfg = w.get("config") if isinstance(w.get("config"), dict) else {}
    env = cfg.get("envelope") if isinstance(cfg.get("envelope"), dict) else None
    src = w if w.get("views") else (env or w)
    views = [v for v in (src.get("views") or []) if isinstance(v, dict)]
    if views:
        return [(v.get("viewId"), v.get("type"), v.get("typeConfig") or {}) for v in views]
    return [(None, w.get("type"), cfg)]


def form_only(current, w):
    """True when this widget offers the caller a create form and no blank row in any view."""
    some_form = False
    for view_id, kind, cfg in _views(w):
        explicit = "allowAddRow" in cfg or "allowCreateRecord" in cfg
        if not explicit and kind not in _ADD_TYPES:
            if cfg.get("allowAdd") is True and widget_op_allowed(current, w, "allowAddRow", "allowAdd", view_id):   # deny-ok: only narrows; _require_widget_op ran
                return False   # another kind of view adds rows itself
            continue
        acts = resolve_add_actions(cfg)
        if acts["addRow"] and widget_op_allowed(current, w, "allowAddRow", "allowAdd", view_id):   # deny-ok: only narrows; _require_widget_op ran
            return False
        if acts["createRecord"] and widget_op_allowed(current, w, "allowCreateRecord", "allowAdd", view_id):   # deny-ok: only narrows; _require_widget_op ran
            some_form = True
    return some_form


def _has_form(current, tid):
    from .router_recordform import _path
    from .tenant_paths import NS_DRAFT, NS_LIVE
    tenant_id = current.get("tenant_id")
    ns = gate_namespace(current) if os.path.exists(_path(tid, tenant_id, NS_DRAFT)) else NS_LIVE
    cfg = read_config_or_refuse(_path(tid, tenant_id, ns), "add_form_only.config", tid=tid)
    return bool(normalize_record_forms(cfg, tid).get("forms"))


def refuse_blank_row(current, tid, pageId, widgetId, recordTableId=None):
    from .table_reach import unrestricted
    if not widgetId or unrestricted(current):
        return
    kind, w = resolve_op_context(current, pageId, widgetId, record_table_id=recordTableId)
    found = w if kind == "record" else [w]
    widgets = [x for x in (found or []) if isinstance(x, dict) and not x.get("_section_header")]
    if widgets and all(form_only(current, x) for x in widgets) and _has_form(current, tid):
        raise HTTPException(status_code=403, detail="Records are added here through the form")
