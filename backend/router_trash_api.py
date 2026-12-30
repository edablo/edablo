# SPDX-License-Identifier: AGPL-3.0-or-later
"""Deleted records: the list and the restore (T93, T2629).

GET  /api/trash/rows          the deleted records of one table (Databases)
POST /api/trash/restore-rows  several records at once (the list, undo of a bulk delete)
POST /api/trash/restore       one record (undo of a delete, Ctrl+Z)

Who may see and restore what is ONE rule for all three: deleted_rows.rule.

T2412: the work runs in the threadpool (it was sync Baserow and PG calls on the
event loop); the audit-log reinsert is owner-only, reads the tenant's own log, and
posts the snapshot with the keys it was written with.
"""
import logging
import re

from fastapi import APIRouter, Body, Depends, HTTPException, Query
from fastapi.concurrency import run_in_threadpool   # T1102
from fastapi.responses import JSONResponse
from .deps import get_current_user
from .tenant_context import require_table_in_tenant, require_table_for_restore
from . import deleted_rows as _dr   # T2629
from . import sql_ident as _sid
from .audit import log_changes_bulk, secret_field_keys
from .permissions import effective_roles as _perm_effective_roles   # T1102
from .router_baserow import _pg
from .baserow_admin import _br_j

router = APIRouter()
_log = logging.getLogger(__name__)
_FIELD_KEY = re.compile(r"^field_\d+$")
NOT_IN_TRASH = "Row not in Baserow trash - cannot restore"
NOT_YOURS = "Only the owner, or the user who deleted this row (within 24 hours), may restore it"
MAX_ROWS = 200


def _int_or_400(raw, key):
    try:
        v = int(raw)
    except (TypeError, ValueError):
        raise HTTPException(400, "%s must be a number" % key)
    if v <= 0:
        raise HTTPException(400, "%s must be a number" % key)
    return v


def reinsert_payload(snapshot, secret=()):
    """(payload, user_field_names) for a delete snapshot from panel.audit_log.
    Since T85 the snapshot is keyed field_<id>, which Baserow accepts only WITHOUT
    ?user_field_names=true (with it, every key was an unknown name -> an empty
    row). Older snapshots are keyed by field title and keep the old form.
    `secret` = the password columns, under both names: the history holds a mask (T2719) or,
    before that, a hash, and writing either sets it AS the password -- so the field stays
    empty (T2726)."""
    payload = {k: v for k, v in (snapshot or {}).items()
               if str(k).lower() not in ("id", "order", "trashed") and k not in secret}
    by_id = bool(payload) and all(_FIELD_KEY.match(str(k)) for k in payload)
    return payload, not by_id


def _reinsert(current, table_id, row_id):
    """Audit-log reinsert of a row that is fully purged from PG. Owner only: it writes
    a whole historic row with the admin identity, past field edit rules. -> new row id."""
    conn = _pg()
    try:
        cur = conn.cursor()
        # T2577: a row that is not deleted (restored by somebody meanwhile) is not written twice.
        cur.execute(f'SELECT 1 FROM "{_sid.tbl(table_id)}" WHERE id=%s AND NOT trashed', (row_id,))
        if cur.fetchone():
            raise HTTPException(409, "This row is not deleted")
        cur.execute(
            "SELECT changes FROM panel.audit_log "
            "WHERE tenant_id=%s AND action='delete' AND table_id=%s AND row_id=%s "
            "ORDER BY ts DESC LIMIT 1", (str(current["tenant_id"]), table_id, row_id))
        arow = cur.fetchone()
        secret = secret_field_keys(cur, table_id)
    finally:
        conn.close()
    if not (arow and arow[0] and isinstance(arow[0], dict)):
        raise HTTPException(404, "Row not in Baserow trash or audit log - cannot restore")
    payload, by_name = reinsert_payload(arow[0].get("row", {}) or {}, secret)
    qs = "?user_field_names=true" if by_name else ""
    new = _br_j(f"/api/database/rows/table/{table_id}/{qs}", method="POST", body=payload,
                raise_400_as_422=True)
    return (new or {}).get("id") or row_id


def _is_owner(current):
    return 'owner' in _perm_effective_roles(current)


def _restore_one(current, table_id, row_id):
    """The sync part, in the threadpool. -> (method, row id now holding the data)."""
    # T1102 (the maintainer: "make it tight"): restoring a row is the inverse of deleting it.
    # 403 = not your delete, 404 = outside your row rule, in the words of a row that
    # is not in the trash (T2462). Asked BEFORE anything is restored.
    own, inside = _dr.judge(current, table_id, [row_id]).get(row_id, (_is_owner(current), True))
    if not own:
        raise HTTPException(403, NOT_YOURS)
    if not inside:
        raise HTTPException(404, NOT_IN_TRASH)
    method = _dr.restore(table_id, [row_id]).get(row_id)
    if method:
        return method, row_id
    if not _is_owner(current):
        raise HTTPException(404, NOT_IN_TRASH)
    return "audit_log_reinsert", _reinsert(current, table_id, row_id)


def _restore_many(current, table_id, ids):
    verdict = _dr.judge(current, table_id, ids)
    allowed = [i for i in ids if verdict.get(i) == (True, True)]
    done = _dr.restore(table_id, allowed) if allowed else {}
    # one reason for every record that stays: a foreign record is not told apart from one that is gone
    return done, [i for i in ids if i not in done], _dr.dead_links(current, table_id, done)


def _log_restore(table_id, done, current):
    log_changes_bulk("restore", table_id, sorted(done), {i: {"method": m} for i, m in done.items()}, current)


async def _after(current, table_id, done):
    """Repaint the open pages and write the history. The records are back already, so
    nothing here may fail the answer. {row id: method}"""
    if not done:
        return
    try:
        # direct_pg passes Baserow by, so no websocket event refreshes caches or tabs
        from .router_stat import _ROW_CACHE
        _ROW_CACHE.pop(str(table_id))
    except Exception as exc:   # noqa: BLE001
        _log.warning("[trash] stat cache not invalidated for %s: %s", table_id, exc)
    try:
        from .sse import broadcast
        await broadcast(str(table_id), changed=sorted(done))
    except Exception as exc:   # noqa: BLE001 -- the restore itself succeeded
        _log.warning("[trash] live update not sent for %s: %s", table_id, exc)
    try:
        await run_in_threadpool(_log_restore, table_id, done, current)
    except Exception as exc:   # noqa: BLE001
        _log.warning("[AUDIT] restore log skipped: %s", exc)


@router.get("/api/trash/rows")
def list_trashed_rows(table_id: int = Query(...), limit: int = Query(50, ge=1, le=_dr.MAX_PAGE),
                      offset: int = Query(0, ge=0), current=Depends(get_current_user)):
    """T2629: the records of a table that were deleted and can still be restored, newest
    first: name, number, when, by whom, time left. The same rule as the restore."""
    require_table_in_tenant(table_id, current["tenant_id"])
    return JSONResponse(_dr.list_deleted(current, table_id, limit, offset))


@router.post("/api/trash/restore-rows")
async def restore_trash_rows(body: dict = Body(...), current=Depends(get_current_user)):
    """T2629: bring several records of one table back in one step."""
    table_id = _int_or_400(body.get("table_id"), "table_id")
    raw = body.get("row_ids")
    if not isinstance(raw, list) or not raw:
        raise HTTPException(400, "row_ids must be a list of numbers")
    ids = list(dict.fromkeys(_int_or_400(i, "row_ids") for i in raw))
    if len(ids) > MAX_ROWS:
        raise HTTPException(400, "At most %d records in one step" % MAX_ROWS)
    await run_in_threadpool(require_table_for_restore, table_id, current["tenant_id"])
    done, failed, dead = await run_in_threadpool(_restore_many, current, table_id, ids)
    await _after(current, table_id, done)
    return JSONResponse({"restored": sorted(done), "failed": failed, "dead_links": dead})


@router.post("/api/trash/restore")
async def restore_trash_row(body: dict = Body(...), current=Depends(get_current_user)):
    """Restore a deleted row: Baserow trash -> direct PG un-trash -> audit-log reinsert."""
    body = body if isinstance(body, dict) else {}
    table_id = _int_or_400(body.get("table_id"), "table_id")
    row_id = _int_or_400(body.get("row_id"), "row_id")
    await run_in_threadpool(require_table_for_restore, table_id, current["tenant_id"])
    method, restored_id = await run_in_threadpool(_restore_one, current, table_id, row_id)
    await _after(current, table_id, {restored_id: method})
    return JSONResponse({"restored": True, "method": method})
