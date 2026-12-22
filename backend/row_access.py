# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2371 -- the two boundaries of a row NAMED IN A REQUEST, for the routes that
are not row routes: a tile inside a record, an AI fill, a lookup resolver.

They read a row the caller points at and answer with something DERIVED from it
(a count, a model's text, the ids behind it), so nobody thought of them as row
reads. Measured on the sandbox 2026-12-15 as a role with a row rule:
POST /api/ai/fill-fields returned the name of a hidden row word for word, and
the value of a field hidden from the role; /api/stat counted the records linked
to a hidden row.

The rules live where they always did (table_reach, row_scope through
baserow_rows_common); this module only asks both in one call, so a caller
cannot ask the first and forget the second. check_row_scope_write_coverage.py
fails a new route that takes a row id and calls none of them.
"""
from fastapi import HTTPException

from .baserow_rows_common import _require_rows_in_scope, _require_table_reach
from .permissions import blocked_cols_for_request, is_widget_accessible
from .row_scope import row_scope_ids
from .table_reach import require_table_reachable
from .tenant_context import require_table_in_tenant


def require_row_access(current, table_id, row_ids):
    """403 = no way to the table, 404 = the row is outside the caller's rule."""
    tid = int(table_id)
    _require_table_reach(current, tid)
    _require_rows_in_scope(current, tid, list(row_ids))


def require_table_read(current, table_id, page_id=None, widget_id=None):
    """T2443: may this caller read this table through this widget? -> the table id.
    404 = not a table of this workspace, 403 = not their widget, or no way to the
    table. The three questions every widget data route asked by hand, in this
    order. Fields (blocked_cols_for_request) and rows (scoped_where) are still
    the query's own job: they shape the answer, they do not refuse it."""
    try:
        tid = int(table_id)
    except (TypeError, ValueError):   # T2481: '' from an unconfigured tile was a ValueError -> 500
        raise HTTPException(status_code=404, detail="Table not found")
    require_table_in_tenant(tid, current["tenant_id"])
    if not is_widget_accessible(current, page_id, widget_id):
        raise HTTPException(status_code=403, detail="Your role is not allowed to access this widget")
    require_table_reachable(current, tid)   # T1953
    return tid


def require_host_row(current, host_table, host_row):
    """The record a tile sits in ({hostTable, hostRow} from the client). Nothing
    named = nothing to ask. The tenant check is HERE and not only next to
    `linkField`: a filter value taken from the host row reads that row with no
    link field in the request at all."""
    if not host_table:
        return
    require_table_in_tenant(host_table, current["tenant_id"])
    if host_row:
        require_row_access(current, host_table, [host_row])


def visible_ids(current, table_id, ids):
    """`ids` without the rows the caller's rule hides, order kept."""
    mine = row_scope_ids(int(table_id), current)
    return list(ids) if mine is None else [i for i in ids if int(i) in mine]


def require_fill_access(current, req, placeholder_re):
    """POST /api/ai/fill-fields. The engine reads the row with its own SELECT,
    and in INLINE mode the caller writes the prompt and picks the source -- so a
    prompt of one {field_X} placeholder is a read of that field. Config mode
    reads what the designer configured; only the fields asked for are judged.

    For the HTTP route only: the background recompute runs the engine directly,
    after a write that passed its own gates (a write-only form fills a row its
    author may not read back)."""
    require_row_access(current, req.tableId, [req.rowId])
    asked = {str(k).strip() for k in (req.fieldIds or [])}
    if req.source is not None:
        asked.add((req.source.field_id or "").strip())
        for text in [req.prompt, *(req.instructions or {}).values()]:
            asked |= set(placeholder_re.findall(text or ""))
    if asked & set(blocked_cols_for_request(current, req.tableId) or ()):
        raise HTTPException(status_code=403, detail="No access to one or more fields")
