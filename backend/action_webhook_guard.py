# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/action_webhook_guard.py -- T2405 (Gemini audit, part 5).
#
# Everything here exists because the server attaches N8N_WEBHOOK_SECRET to the
# requests it sends to n8n. That header is SERVER AUTHORITY: an n8n workflow that
# checks it trusts the call as "EDABLO decided this". So no value that decides
# WHERE such a request goes or WHAT it claims to be about may come from the
# browser. Before T2405 three did:
#
#   1. /api/actions/fire-url took the URL itself from the request body. Any
#      logged-in user of any tenant could make the server call ANY path on an
#      allowlisted n8n host with the secret (measured on beta, role1, 2026-12-15:
#      a made-up path came back with n8n's own "webhook is not registered").
#   4. the n8n payload took tableId / fields from the request, and resolved the
#      table NAME with a raw SELECT that knows no tenant -- another tenant's table
#      name could ride in a payload, and `fields` was whatever the client said.
#
# The cure is one rule in two places: the client names THINGS (table, row,
# field), the server reads what they hold, through the ordinary scoped read
# (get_table_record: tenant, widget gate, field strip, row scope), so a caller
# can only ever cause a request it could have caused by clicking.

import json

from fastapi import HTTPException

from .tenant_context import require_table_in_tenant


def _int_or_400(v, what):
    try:
        n = int(str(v).replace('field_', ''))
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail=f'{what} is required')
    if n <= 0:
        raise HTTPException(status_code=400, detail=f'{what} is required')
    return n


def read_row(table_id, row_id, ctx, page_id=None, widget_id=None):
    """The row as THIS caller may see it -- the same read a record view makes, so
    a row or a field the caller may not see is not here either (404 / absent)."""
    from .router_baserow import get_table_record
    resp = get_table_record(table_id=str(table_id), row_id=int(row_id),
                            pageId=page_id or None, widgetId=widget_id or None, current=ctx)
    body = resp.body
    return json.loads(body.decode('utf-8') if isinstance(body, (bytes, bytearray)) else body)


def resolve_silent_button_url(body, ctx):
    """POST /api/actions/fire-url: the URL of a SILENT formula button, read on the
    server from the cell the caller pressed. Body = {tableId, rowId, fieldId}
    (+ optional pageId/widgetId, which only NARROW the read). A bare {url} is
    refused -- that was the hole."""
    if body.get('url') and not body.get('fieldId'):
        raise HTTPException(status_code=400,
                            detail='This button needs a page reload (the app was updated)')
    table_id = _int_or_400(body.get('tableId'), 'tableId')
    row_id = _int_or_400(body.get('rowId'), 'rowId')
    field_id = _int_or_400(body.get('fieldId'), 'fieldId')
    tenant_id = (ctx or {}).get('tenant_id')
    require_table_in_tenant(table_id, tenant_id)          # 404 cross-tenant

    col = 'field_%d' % field_id
    from .permissions_common import _field_meta_fields
    entry = _field_meta_fields(table_id, tenant_id).get(col)
    if not (isinstance(entry, dict) and entry.get('webhookSilent') is True):
        # Only a field the designer marked "run in background" is a server-side
        # call at all; every other formula button is a plain link the browser opens.
        raise HTTPException(status_code=403, detail='This field is not a background button')
    # The UI locks the button when the role may not edit the field (T112 parity,
    # tableColumnDefs _btnLocked); the server says the same.
    from .permissions_fields import edit_blocked_cols_for_request
    if col in edit_blocked_cols_for_request(ctx, table_id):
        raise HTTPException(status_code=403, detail='Your role may not run this button')

    from .pg import pg_connect
    from .schema_lookup import field_catalog
    conn = pg_connect()
    try:
        title = next((n for f, n, _m in field_catalog(conn.cursor(), table_id) if int(f) == field_id), None)
    finally:
        conn.close()
    if title is None:
        raise HTTPException(status_code=404, detail='Field not found')
    row = read_row(table_id, row_id, ctx, body.get('pageId'), body.get('widgetId'))
    cell = row.get(title)
    url = cell.get('url') if isinstance(cell, dict) else None
    if not url or not isinstance(url, str):
        # Field stripped for this role, or the formula produced nothing.
        raise HTTPException(status_code=404, detail='This button has no address for this record')
    return url.strip()


def server_webhook_context(context, ctx, *, record_table_id=None):
    """The record part of an n8n payload, rebuilt on the server (point 4).

    tableId: the record layout's (already tenant-checked) table when the button
    lives on one; otherwise the client's, kept ONLY if it is a table of the
    caller's tenant. rowId: an int, and only with a table. fields: the row read
    through the caller's own scoped read -- same shape the client used to send
    (the grid / record row), so n8n workflows that read payload.fields keep
    working, but it can no longer say anything the caller could not see.
    recordUuid is taken from that row as well."""
    context = context if isinstance(context, dict) else {}
    tenant_id = (ctx or {}).get('tenant_id')
    out = {'tableId': None}
    tid = record_table_id if record_table_id is not None else context.get('tableId')
    if tid is not None and str(tid).strip() != '':
        try:
            require_table_in_tenant(tid, tenant_id)
            out['tableId'] = int(tid)
        except HTTPException:
            out['tableId'] = None      # a foreign / bogus id is simply not carried
    if out['tableId'] is None or context.get('rowId') is None:
        return out
    try:
        row_id = int(context.get('rowId'))
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail='rowId must be a number')
    # The read IS the access check: a row the caller may not open is a 404 here,
    # exactly as when they try to open it.
    # No page/widget context on purpose: run_action has already gated the
    # page and the widget (point 2), and a SECTION id (header buttons) is not a
    # data widget the read could resolve -- it would refuse for the wrong reason.
    row = read_row(out['tableId'], row_id, ctx)
    out['rowId'] = row_id
    out['fields'] = row
    uuid = row.get('uuid') if isinstance(row, dict) else None
    if uuid is None and isinstance(row, dict):
        uuid = row.get('Uuid')
    if uuid is not None:
        out['recordUuid'] = uuid
    return out
