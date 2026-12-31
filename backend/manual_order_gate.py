# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/manual_order_gate.py
"""T2517 -- who may write a manual order that has a name (the maintainer, 2026-12-22).

Such an order lives in a number field of the table, so putting a list in order
writes that field of many rows at once: a bulk-patch, which used to need "Bulk edit
selected rows" as well. (An order of the whole table, "Global", moves one row at a
time through /move: require_move below.) Now: where the widget has Manual order switched on,
everybody who may edit rows of the table may put them in order.

What is granted is exactly that write. Every item of the request names the order
field of THIS widget and nothing else, else the answer is False and the ordinary
Bulk edit switch decides, as before. The gates around it do not move: the reach of
the table, the rows the caller may see, visibility and editRoles of the field.
"""
from fastapi import HTTPException

from .baserow_client import _pg
from .baserow_rows_common import _require_bound, _require_widget_op
from .permissions import blocked_cols_for_request, edit_blocked_cols_for_request, resolve_op_context, widget_op_allowed
from .schema_lookup import field_catalog
from .table_reach import unrestricted
from .validate import READONLY_MODELS

_NOT_FIELDS = ("id", "Id", "order")
# The role list is stored as `manualOrderPerms`; asking for "manualOrderEnabled" looked
# for a key nobody writes, so the role button of Manual order bound nobody (T2517).
_OP = "manualOrder"


def _only_title(items):
    """The one field title every item writes, or None."""
    titles = set()
    for it in items:
        if not isinstance(it, dict):
            return None
        own = [k for k in it if k not in _NOT_FIELDS]
        if len(own) != 1:
            return None
        titles.add(own[0])
    return titles.pop() if len(titles) == 1 else None


def _order_views(w, kind, col=None):
    """Ids of the widget's views with a manual order of `kind` (kept in column `col`)."""
    env = ((w or {}).get("config") or {}).get("envelope")   # a list on a record card
    for v in (w or {}).get("views") or (env if isinstance(env, dict) else {}).get("views") or []:
        tc = v.get("typeConfig") if isinstance(v, dict) else None
        if isinstance(tc, dict) and tc.get("manualOrderEnabled") is True \
                and (tc.get("manualOrderKind") or "field") == kind and (col is None or tc.get("manualOrderFieldId") == col):
            yield v.get("viewId")


def _offered(current, w, kind, col=None):
    # deny-ok: False leaves the caller with the ordinary gate, or with a 403
    return any(widget_op_allowed(current, w, _OP, view_id=v) for v in _order_views(w, kind, col))


def _edits_rows(current, table_id, fields, col):
    """May the caller edit anything in a row besides its position? The order field is
    made by the panel and nobody narrows it, so it cannot answer this itself."""
    shut = blocked_cols_for_request(current, table_id) | edit_blocked_cols_for_request(current, table_id)
    return any(c != col and model not in READONLY_MODELS and c not in shut for c, _title, model in fields)


def _fields(table_id):
    conn = _pg()
    try:
        cur = conn.cursor()
        return [("field_%s" % f[0], f[1], f[2]) for f in field_catalog(cur, table_id)]
    finally:
        conn.close()


def grants(current, page_id, widget_id, table_id, items, record_table_id=None):
    """True = this bulk-patch only orders rows and the caller may do that here."""
    title = _only_title(items)
    # A token has no list to drag in: its bulk writes keep asking for Bulk edit.
    if title is None or record_table_id is not None or ((current or {}).get("session") or {}).get("pat"):
        return False
    kind, w = resolve_op_context(current, page_id, widget_id)
    if kind != "widget":
        return False
    fields = _fields(table_id)
    col = next((c for c, t, _m in fields if t == title), None)
    if col is None or not _offered(current, w, "field", col):
        return False
    _require_bound(current, w, table_id, [(_OP, None)])
    return _edits_rows(current, table_id, fields, col)


def require_move(current, page_id, widget_id, table_id, record_table_id=None):
    """403 unless this widget lets the caller move rows in the table's own order."""
    _require_widget_op(current, page_id, widget_id, [(_OP, None)], recordTableId=record_table_id, table_id=table_id)
    if unrestricted(current):
        return
    kind, w = resolve_op_context(current, page_id, widget_id, record_table_id=record_table_id)
    # a card answers with a list: one block in several layouts, the person sees one of them
    shown = [w] if kind == "widget" else [x for x in w or [] if not x.get("_section_header")] if kind == "record" else None
    if shown is not None and not (any(_offered(current, x, "native") for x in shown)
                                  and _edits_rows(current, table_id, _fields(table_id), None)):
        raise HTTPException(status_code=403, detail="Your role may not do this on this widget")
