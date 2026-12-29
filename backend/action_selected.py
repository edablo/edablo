# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/action_selected.py -- T2035 part 2: a "Set field values" button on a TABLE
# widget that acts on the rows the user SELECTED ("Extend selected to next Friday").
#
# Same trust model as the record button (router_actions setValues): the values come
# from the server-resolved button, never from the request, and NOTHING is written
# here -- the client writes each row through the ordinary PATCH, which keeps the
# field-level write gate, the audit diff and the SSE fan-out. What this adds is
# the per-row resolution: a VALUE source (next Friday after the current date) is
# computed from EACH row's own value, so every row gets its own Friday.
#
# The rows are read through get_table_record with the page widget as context --
# the scoped read: tenant, widget access, table reach and row scope all apply, so
# a row id the caller may not see is a 404 here exactly as it is everywhere else.
from fastapi import HTTPException

from .action_dynamic_values import _resolve_dynamic_value, base_value, VALUE_SOURCES
from .pg import pg_connect
from .schema_lookup import field_catalog
from .tenant_context import require_table_in_tenant

SELECTED_CAP = 200   # one confirm, one undo step; more than this is a bulk job, not a button


def selected_rows(context):
    """(table id, row ids) the request names, bounded."""
    try:
        table_id = int((context or {}).get('tableId'))
        row_ids = [int(r) for r in ((context or {}).get('rowIds') or [])]
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail='This action needs the selected rows')
    row_ids = list(dict.fromkeys(r for r in row_ids if r > 0))
    if not row_ids:
        raise HTTPException(status_code=400, detail='No rows are selected')
    if len(row_ids) > SELECTED_CAP:
        raise HTTPException(status_code=422, detail={
            'error': 'Too many rows selected for this button', 'selected': len(row_ids), 'max': SELECTED_CAP})
    return table_id, row_ids


def resolve_selected(values, context, ctx, page_id, widget_id):
    import json
    table_id, row_ids = selected_rows(context)
    require_table_in_tenant(table_id, ctx.get('tenant_id'))
    conn = pg_connect()
    try:
        id_to_title = {int(fid): name for fid, name, _m in field_catalog(conn.cursor(), table_id)}
    finally:
        conn.close()
    titled, missing = {}, []
    for key, val in values.items():
        try:
            fid = int(str(key).replace('field_', ''))
        except (TypeError, ValueError):
            missing.append(str(key)); continue
        if fid not in id_to_title:
            missing.append(str(key))
        else:
            titled[id_to_title[fid]] = val
    if missing:
        raise HTTPException(status_code=422, detail={
            'error': 'This button names field(s) that are no longer in the table', 'fields': missing})
    needs_row = any(isinstance(v, dict) and v.get('src') in VALUE_SOURCES for v in titled.values())
    from .router_baserow import get_table_record
    rows = []
    for rid in row_ids:
        cur = {}
        if needs_row:
            resp = get_table_record(table_id=str(table_id), row_id=rid, pageId=page_id, widgetId=str(widget_id) if widget_id is not None else None, current=ctx)
            cur = json.loads(resp.body.decode('utf-8') if isinstance(resp.body, (bytes, bytearray)) else resp.body)
        rows.append({'rowId': rid, 'values': {t: _resolve_dynamic_value(v, ctx, base_value(v, t, cur, id_to_title)) for t, v in titled.items()}})
    return {'ok': True, 'kind': 'setValues', 'scope': 'selected', 'tableId': str(table_id), 'rows': rows}
