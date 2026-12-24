# SPDX-License-Identifier: AGPL-3.0-or-later
"""Soft-delete restore endpoint (T93: list/purge removed, restore kept for global undo).

POST /api/trash/restore is consumed by the global undo flow (useRowOps)
when undoing a row delete (Ctrl+Z). Native Baserow trash is preserved.

T2412: the work runs in the threadpool (it was sync Baserow and PG calls on the
event loop); a non-owner must still have a way to the table and the row must be
inside their row rule (T2462: asked of the TRASHED row, before anything is restored); the audit-log reinsert is owner-only, reads the
tenant's own log, and posts the snapshot with the keys it was written with.
"""
import logging
import re

from fastapi import APIRouter, Body, Depends, HTTPException
from fastapi.concurrency import run_in_threadpool   # T1102
from fastapi.responses import JSONResponse
from .deps import get_current_user
from .tenant_context import require_table_in_tenant
from . import sql_ident as _sid
from .audit import log_change, _actor as _audit_actor
from .permissions import effective_roles as _perm_effective_roles   # T1102
from .router_baserow import _pg
from .baserow_admin import _br_j

router = APIRouter()
_log = logging.getLogger(__name__)
_FIELD_KEY = re.compile(r"^field_\d+$")
NOT_IN_TRASH = "Row not in Baserow trash - cannot restore"


def _own_recent_delete(tenant_id, table_id, row_id, actor):
    """T1102: did THIS actor delete this row, and was that the row's latest
    delete, within 24 h? Read from panel.audit_log (see restore_trash_row)."""
    conn = _pg()
    try:
        cur = conn.cursor()
        cur.execute(
            "SELECT lower(actor), ts > now() - interval '24 hours' FROM panel.audit_log "
            "WHERE tenant_id=%s AND action='delete' AND table_id=%s AND row_id=%s "
            "ORDER BY id DESC LIMIT 1",
            (tenant_id, table_id, row_id))
        r = cur.fetchone()
        return bool(r) and r[0] == actor and bool(r[1])
    finally:
        conn.close()


def _int_or_400(raw, key):
    try:
        v = int(raw)
    except (TypeError, ValueError):
        raise HTTPException(400, "%s must be a number" % key)
    if v <= 0:
        raise HTTPException(400, "%s must be a number" % key)
    return v


def reinsert_payload(snapshot):
    """(payload, user_field_names) for a delete snapshot from panel.audit_log.
    Since T85 the snapshot is keyed field_<id>, which Baserow accepts only WITHOUT
    ?user_field_names=true (with it, every key was an unknown name -> an empty
    row). Older snapshots are keyed by field title and keep the old form."""
    payload = {k: v for k, v in (snapshot or {}).items()
               if str(k).lower() not in ("id", "order", "trashed")}
    by_id = bool(payload) and all(_FIELD_KEY.match(str(k)) for k in payload)
    return payload, not by_id


def _restore(current, table_id, row_id, is_owner):
    """The sync part, in the threadpool. -> (method, row id now holding the data)."""
    # 1) Baserow trash restore API (recent deletions, within purge window)
    try:
        _br_j("/api/trash/restore/", method="PATCH",
              body={"trash_item_type": "row", "trash_item_id": row_id,
                    "parent_trash_item_id": table_id})
        return "baserow_trash", row_id
    except HTTPException:
        pass

    # 2) Direct PG un-trash (row still present but trash entry already gone)
    conn = _pg()
    try:
        cur = conn.cursor()
        cur.execute(
            f'UPDATE "{_sid.tbl(table_id)}" SET trashed=false '
            f'WHERE id=%s AND trashed=true RETURNING id', (row_id,))
        if cur.fetchone():
            cur.execute(
                "DELETE FROM core_trashentry WHERE trash_item_type='row' "
                "AND trash_item_id=%s AND parent_trash_item_id=%s", (row_id, table_id))
            conn.commit()
            return "direct_pg", row_id
        conn.rollback()
    except Exception as exc:   # noqa: BLE001 -- fall through to the audit log, but say why
        _log.warning("[trash] direct un-trash failed table=%s row=%s: %s", table_id, row_id, exc)
        try:
            conn.rollback()
        except Exception as exc2:   # noqa: BLE001
            _log.warning("[trash] rollback failed: %s", exc2)
    finally:
        conn.close()

    # 3) Audit-log reinsert (row fully purged from PG). Owner only: it writes a
    # whole historic row with the admin identity, past field edit rules.
    if not is_owner:
        raise HTTPException(404, NOT_IN_TRASH)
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
    finally:
        conn.close()
    if not (arow and arow[0] and isinstance(arow[0], dict)):
        raise HTTPException(404, "Row not in Baserow trash or audit log - cannot restore")
    payload, by_name = reinsert_payload(arow[0].get("row", {}) or {})
    qs = "?user_field_names=true" if by_name else ""
    new = _br_j(f"/api/database/rows/table/{table_id}/{qs}", method="POST", body=payload,
                raise_400_as_422=True)
    return "audit_log_reinsert", (new or {}).get("id") or row_id


def _require_restorable(current, table_id, row_id):
    """T2462 (R2-05): what a non-owner must still be allowed, asked BEFORE the restore.

    The row rule used to be asked of the row once it was back (it filters live rows),
    and a refused row was deleted again: for a moment it was visible, Baserow's events
    and automations had fired, and when the second delete failed it stayed. The rule is
    a WHERE over the row's own cells and links, and a trashed row keeps both, so it is
    evaluated here for that one row with the `NOT trashed` part left out.

    404 in the words of a row that is not in the trash: the same answer for both.
    A rule or a page list that cannot be read refuses (503)."""
    from . import op_reach, row_scope
    from .permissions_common import refuse_unreadable
    try:
        may = op_reach.may_delete_rows(current, table_id)
        conn = _pg()
        try:
            cur = conn.cursor()
            frag, params = row_scope.row_scope_where(cur, table_id, current)
            if frag == row_scope.DENY_SQL:
                inside = False
            elif not frag:
                inside = True
            else:
                cur.execute(f'SELECT 1 FROM "{_sid.tbl(table_id)}" t WHERE t.id = %s{frag}',
                            [row_id, *params])
                inside = cur.fetchone() is not None
        finally:
            conn.close()
    except HTTPException:
        raise
    except Exception:
        refuse_unreadable("router_trash_api._require_restorable", tid=table_id)
    if not may:
        raise HTTPException(403, "Your role may no longer delete rows of this table, so it cannot restore them")
    if not inside:
        raise HTTPException(404, NOT_IN_TRASH)


def _invalidate(table_id):
    """direct_pg bypasses Baserow, so no websocket event refreshes caches or tabs."""
    try:
        from .router_stat import _ROW_CACHE
        _ROW_CACHE.pop(str(table_id))
    except Exception as exc:   # noqa: BLE001
        _log.warning("[trash] stat cache not invalidated for %s: %s", table_id, exc)


def _log_restore(table_id, row_id, method, current):
    log_change("restore", table_id, row_id, {"method": method}, current)


@router.post("/api/trash/restore")
async def restore_trash_row(body: dict = Body(...), current=Depends(get_current_user)):
    """Restore a deleted row: Baserow trash -> direct PG un-trash -> audit-log reinsert."""
    body = body if isinstance(body, dict) else {}
    table_id = _int_or_400(body.get("table_id"), "table_id")
    row_id = _int_or_400(body.get("row_id"), "row_id")
    await run_in_threadpool(require_table_in_tenant, table_id, current["tenant_id"])
    # T1102 (the maintainer: "make it tight"): restoring a row is the inverse of deleting
    # it, and this route had no gate beyond tenant membership -- any member could
    # resurrect any row anyone had ever deleted. Baserow's trash entry cannot say
    # WHO deleted (the panel deletes through the service token), the panel's own
    # audit log can. Owner: always. Anyone else: only their OWN deletion -- the
    # latest delete entry of this row carries their login -- and only within 24
    # hours, which is exactly what the global undo (useRowOps, RecordDeleteHost,
    # Calendar undo/redo) needs and nothing more.
    is_owner = 'owner' in _perm_effective_roles(current)
    if not is_owner:
        # T2412: and only while they still have a way to the table.
        from .row_access import _require_table_reach
        await run_in_threadpool(_require_table_reach, current, table_id)
        actor = (_audit_actor(current) or '').strip().lower()
        own_recent = bool(actor) and await run_in_threadpool(
            _own_recent_delete, str(current["tenant_id"]), table_id, row_id, actor)
        if not own_recent:
            raise HTTPException(status_code=403,
                                detail="Only the owner, or the user who deleted this row (within 24 hours), may restore it")
        await run_in_threadpool(_require_restorable, current, table_id, row_id)

    method_used, restored_id = await run_in_threadpool(_restore, current, table_id, row_id, is_owner)

    if method_used == "direct_pg":
        _invalidate(table_id)
        try:
            from .sse import broadcast
            await broadcast(str(table_id), changed=[restored_id])
        except Exception as exc:   # noqa: BLE001 -- the restore itself succeeded
            _log.warning("[trash] live update not sent for %s: %s", table_id, exc)

    try:
        await run_in_threadpool(_log_restore, table_id, restored_id, method_used, current)
    except Exception as _ae:   # noqa: BLE001
        _log.warning("[AUDIT] restore log skipped: %s", _ae)
    return JSONResponse({"restored": True, "method": method_used})
