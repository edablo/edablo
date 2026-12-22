# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2443 -- ids that arrive from a client, checked against the workspace.

The panel talks to Baserow with ONE admin account and to PostgreSQL with one
login, so neither of them refuses another company's id. A table id has its check
in tenant_context.require_table_in_tenant; this module is the same for what hangs
under a table (fields) and for lists of ids.

Every miss answers 404 "not found", never 403: whether the id exists in another
workspace is not the caller's business. A database that does not answer raises
(503 from pg_connect), it never counts as "belongs".
"""
import re

from fastapi import HTTPException

from .pg import pg_connect
from .tenant_context import require_table_in_tenant


_NUMBER = re.compile(r"-?[0-9]{1,18}")


def number_or_none(value):
    """7 from 7, 7.0, "7" or " 7 "; None for anything else ("--5", "\u0665", True, NaN,
    a number no bigint column holds)."""
    if isinstance(value, bool):
        return None
    if isinstance(value, float):
        if not value.is_integer():
            return None
        value = int(value)
    text = str(value).strip() if isinstance(value, (int, str)) else ""
    return int(text) if _NUMBER.fullmatch(text) else None


def request_int(value, what="id"):
    """T2513: a number from a request; 422 when it is not one (a bare int() was a 500)."""
    n = number_or_none(value)
    if n is None:
        raise HTTPException(422, "%s must be a number" % what)
    return n


def field_number(field_id):
    """12 from 12, "12" or "field_12"; 404 for anything else."""
    text = str(field_id if field_id is not None else "").strip()
    if text.startswith("field_"):
        text = text[6:]
    if not (text.isascii() and text.isdigit()) or len(text) > 18:
        raise HTTPException(404, "Field not found")
    return int(text)


def body_id(value, name):
    """An id from a request body as a number; 422 for anything else (T2512)."""
    text = str(value).strip()
    if isinstance(value, bool) or not (text.isascii() and text.isdigit()) or len(text) > 18:
        raise HTTPException(422, {"message": f"{name} must be an id", "error": "invalid_id"})
    return int(text)


def limit_view_id(body, tenant_id):
    """The view a new link field picks its rows from, checked: 422 for a value that
    is not an id, 404 for a view of another company, None when none is given."""
    raw = (body or {}).get("link_row_limit_selection_view_id")
    if not raw:
        return None
    vid = body_id(raw, "link_row_limit_selection_view_id")
    require_definition_refs({"link_row_limit_selection_view_id": vid}, tenant_id)
    return vid


def _field_table(fid, cur=None):
    if cur is not None:
        cur.execute("SELECT table_id FROM database_field WHERE id = %s AND trashed = false", (fid,))
        row = cur.fetchone()
        return int(row[0]) if row else None
    conn = pg_connect()
    try:
        return _field_table(fid, conn.cursor())
    finally:
        conn.close()


def require_field_in_table(field_id, table_id, cur=None):
    """The field's number; 404 unless it is a live field of that table. The table
    itself must already have passed require_table_in_tenant. Pass `cur` when the
    caller holds a connection: a second one per request is how the pool locks up."""
    fid = field_number(field_id)
    if _field_table(fid, cur) != int(table_id):
        raise HTTPException(404, "Field not found")
    return fid


def require_field_in_tenant(field_id, tenant_id):
    """For a request that names a field and no table: the table it lives in, 404
    when that table is not one this workspace may reach."""
    table_id = _field_table(field_number(field_id))
    if table_id is None:
        raise HTTPException(404, "Field not found")
    try:
        require_table_in_tenant(table_id, tenant_id)
    except HTTPException as exc:
        if exc.status_code == 404:
            raise HTTPException(404, "Field not found") from exc
        raise
    return table_id


def require_view_in_tenant(view_id, tenant_id):
    """T2430: the table a view lives in, 404 when it is not one this workspace may reach."""
    text = str(view_id if view_id is not None else "").strip()
    if not (text.isascii() and text.isdigit()) or len(text) > 18:
        raise HTTPException(404, "View not found")
    conn = pg_connect()
    try:
        cur = conn.cursor()
        cur.execute("SELECT table_id FROM database_view WHERE id = %s AND NOT trashed", (int(text),))
        row = cur.fetchone()
    finally:
        conn.close()
    if not row:
        raise HTTPException(404, "View not found")
    try:
        require_table_in_tenant(int(row[0]), tenant_id)
    except HTTPException as exc:
        if exc.status_code == 404:
            raise HTTPException(404, "View not found") from exc
        raise
    return int(row[0])


def require_definition_refs(body, tenant_id):
    """T2430: the ids a field definition can carry besides its link table -- the target
    field of a lookup and the view that limits a link. Baserow only knows its instance."""
    if body.get("target_field_id") is not None:
        require_field_in_tenant(body["target_field_id"], tenant_id)
        body["target_field_id"] = field_number(body["target_field_id"])
    if body.get("link_row_limit_selection_view_id") is not None:
        require_view_in_tenant(body["link_row_limit_selection_view_id"], tenant_id)


def require_tables_in_tenant(table_ids, tenant_id, max_n=200):
    """All of them or 404. Returns the ids as numbers, order kept, no repeats."""
    ids = list(dict.fromkeys(table_ids or []))
    if len(ids) > max_n:
        raise HTTPException(422, "Too many tables in one request (at most %d)" % max_n)
    for t in ids:
        require_table_in_tenant(t, tenant_id)
    return [int(t) for t in ids]


MAX_SCOPE_ROWS = 200_000     # rows one linked-records card can hold (T2404)


def row_ids(values, max_n, what="rows"):
    """Row ids from a request body as numbers; what is not a number is left out, as
    the routes always did. 422 above `max_n`: PostgreSQL refuses a statement with
    more than 65535 parameters, and long before that one request holds a connection
    for everybody."""
    if values is None:
        return []
    if not isinstance(values, (list, tuple, set)):
        raise HTTPException(422, "%s must be a list" % what)
    if len(values) > max_n:
        raise HTTPException(422, "Too many %s in one request (at most %d, got %d)" % (what, max_n, len(values)))
    out = []
    for v in values:
        try:
            out.append(int(v))
        except (TypeError, ValueError):
            continue
    return out
