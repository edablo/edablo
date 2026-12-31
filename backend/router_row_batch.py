# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/router_row_batch.py -- T2728: several ordinary row edits in one request.
#
# The same as that many PATCH .../data/{row_id}, with the same gates for every row, sent to
# Baserow in writes of up to 50 rows (row_batch.py). Not the bulk edit of a table: that is one change a
# person makes to many rows (rows/bulk-patch, right "Bulk edit"). Here each row has its own
# change and its own answer, and nobody can do more with it than with the single edits.
from fastapi import APIRouter, Body, Depends, HTTPException, Query

from . import row_batch
from .baserow_rows_common import _require_rows_in_scope, _require_table_reach, _require_widget_access
from .deps import get_current_user
from .link_targets import LinkCheck
from .tenant_context import require_table_in_tenant
from .tenant_ids import request_int
from .turn_gates import BULK_WRITE, company_turn

router = APIRouter()
BUDGET_S = 110      # no further row is sent after this; a write under way has 60 s more (row_batch.GRACE_S), so it ends before the client's 180 s


def _items(body):
    raw = (body or {}).get("rows")
    if not isinstance(raw, list) or not raw:
        raise HTTPException(status_code=422, detail="rows must be a list of {id, values}")
    if len(raw) > row_batch.MAX:
        raise HTTPException(status_code=422, detail=f"At most {row_batch.MAX} rows per request (got {len(raw)}); split them.")
    out = []
    for it in raw:
        rid = it.get("id") if isinstance(it, dict) else None
        values = it.get("values") if isinstance(it, dict) else None
        if isinstance(rid, bool) or not isinstance(rid, (int, str)) or not str(rid).isdecimal() or not isinstance(values, dict):
            raise HTTPException(status_code=422, detail="Every row must be {id: whole number, values: {field: value}}")
        out.append((request_int(rid, "row id"), values))
    if len({rid for rid, _v in out}) != len(out):
        raise HTTPException(status_code=422, detail="Each row may appear only once per request")
    return out


def _out_of_sight(current, tid, ids):
    """{row id: refusal} of the rows this person may not see; one question when there is none."""
    try:
        _require_rows_in_scope(current, tid, ids)
        return {}
    except HTTPException as e:
        if e.status_code != 404:
            raise
    out = {}
    for rid in ids:
        try:
            _require_rows_in_scope(current, tid, [rid])
        except HTTPException as e:
            if e.status_code != 404:
                raise
            out[rid] = e
    return out


@router.post("/api/baserow/tables/{table_id}/rows/patch-each", dependencies=[company_turn(BULK_WRITE)])
def patch_each_table_row(table_id: str, body: dict = Body(...), pageId: str = Query(None), widgetId: str = Query(None),
                         recordTableId: str = Query(None), current=Depends(get_current_user)):
    """Body: {rows: [{id, values: {title: value}}], whole}. Answer: {rows: [{id, status, code, detail}],
    stopped}: status ok | refused | unknown | skipped, see row_batch.py. `whole`: a row refused
    beforehand means that nothing is written. stopped "time": send the skipped rows again."""
    tid = request_int(table_id, "table id")
    require_table_in_tenant(tid, current["tenant_id"])
    _require_table_reach(current, tid)
    _require_widget_access(current, pageId, widgetId)
    items = _items(body)
    refused = _out_of_sight(current, tid, [rid for rid, _v in items])
    links = LinkCheck(current, tid, pageId, widgetId, record_table_id=recordTableId)   # T2717: the card's picker too
    rows, stopped = row_batch.write_rows(tid, items, current, pageId, widgetId, whole=body.get("whole") is True,
                                         links=links, budget=BUDGET_S, refused=refused)
    return {"rows": rows, "stopped": stopped}
