# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/ai_fill_jobs.py -- T1963: what an AI fill is doing RIGHT NOW, per row.
#
# The auto-recompute (router_ai_fill._recompute_job) runs on a daemon thread:
# 1.5 s settle + a model call of 5-20 s. Nothing on screen said it was running,
# so values "popped in later, or never if it failed". This module is the
# in-flight registry the screen reads:
#   - begin()/end() are called by the job around each model call;
#   - every change is pushed over the page SSE as an `aifill` event (sse.py
#     push_table_event -- named, so it never reads as a data refresh);
#   - GET /api/ai/fill-jobs returns the same state, so a page RELOADED while a
#     job runs still shows it (the SSE only carries what happens after connect);
#   - a failure is kept for FAIL_TTL_S with its reason, so it is shown, not lost.
# Plus POST /api/ai/fill-row: the "Recompute" button, running the SAME engine
# (_recompute_job) for one row, overwriting a hand-edited value only on force.
#
# Memory-only by design: the service is ONE uvicorn process (no --workers), and
# a job does not survive a restart either, so a persisted "running" row would be
# a lie after one. Stale entries expire after RUN_TTL_S for the same reason.

import time
import threading
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from .deps import get_current_user
from .row_access import require_row_access, visible_ids   # T2371
from .table_reach import require_table_reachable
from .tenant_context import require_table_in_tenant

router = APIRouter()

RUN_TTL_S = 180     # a job longer than this is dead (model timeout is well below)
FAIL_TTL_S = 600    # how long a failure stays visible

_lock = threading.Lock()
_running = {}   # (tenant, tid, row) -> {field_key: started_monotonic}
_failed = {}    # (tenant, tid, row) -> {"fields": [...], "error": str, "at": wall}


def _push(tid, row_id, state, fields, **extra):
    try:
        from .sse import push_table_event
        push_table_event(tid, "aifill", {"row": int(row_id), "state": state,
                                         "fields": list(fields), **extra})
    except Exception as e:   # the screen cue must never break the job
        print(f"[AI-FILL] sse push skipped (table={tid} row={row_id}): {e}")


def begin(tenant, tid, row_id, keys):
    keys = [str(k) for k in (keys or []) if k]
    if not keys:
        return
    k = (tenant, int(tid), int(row_id))
    now = time.monotonic()
    with _lock:
        cur = _running.setdefault(k, {})
        for f in keys:
            cur[f] = now
        _failed.pop(k, None)
    _push(tid, row_id, "running", keys)


def end(tenant, tid, row_id, keys, written=None, error=None):
    """Close the given keys. Tolerant: keys that are not running are ignored."""
    keys = [str(f) for f in (keys or []) if f]
    k = (tenant, int(tid), int(row_id))
    with _lock:
        cur = _running.get(k) or {}
        closed = [f for f in keys if cur.pop(f, None) is not None]
        if not cur:
            _running.pop(k, None)
        if error:
            _failed[k] = {"fields": keys, "error": str(error)[:300], "at": time.time()}
    if closed or error:
        _push(tid, row_id, "failed" if error else "done", keys,
              written=[str(w) for w in (written or [])], error=(str(error)[:300] if error else None))


def running_keys(tenant, tid, row_id):
    with _lock:
        return set((_running.get((tenant, int(tid), int(row_id))) or {}).keys())


def snapshot(tenant, tid):
    """{rowId: {"running": [...], "failed": {...}|None}} for one table."""
    tid = int(tid)
    now_m, now_w = time.monotonic(), time.time()
    out = {}
    with _lock:
        for (t, ti, row), cur in list(_running.items()):
            if t != tenant or ti != tid:
                continue
            live = [f for f, at in cur.items() if now_m - at < RUN_TTL_S]
            if live:
                out.setdefault(str(row), {})["running"] = live
        for (t, ti, row), fl in list(_failed.items()):
            if now_w - fl["at"] >= FAIL_TTL_S:
                _failed.pop((t, ti, row), None)
                continue
            if t == tenant and ti == tid:
                out.setdefault(str(row), {})["failed"] = {"fields": fl["fields"], "error": fl["error"]}
    return out


# ── endpoints (mounted under /api/ai by router_ai) ─────────────────────────────

@router.get("/fill-jobs")
def fill_jobs(tableId: int, current=Depends(get_current_user)):
    require_table_in_tenant(tableId, current["tenant_id"])
    require_table_reachable(current, tableId)   # T2371
    rows = snapshot(current["tenant_id"], tableId)
    seen = set(visible_ids(current, tableId, list(rows))) if rows else set()
    from .ai_fill_guard import unreadable_cols
    hide = unreadable_cols(current, tableId) if rows else set()   # T2441 p.3: field ids the role may not see stay out
    cut = {k: _cut_fields(v, hide) for k, v in rows.items() if k in seen}
    return {"rows": {k: v for k, v in cut.items() if v}}


def _cut_fields(st, hide):
    """One row's state without the hidden fields. A part that is only about hidden
    fields is left out whole: an empty entry still says a job ran (T2461)."""
    from .ai_fill_guard import cut_error
    out = {}
    running = [f for f in st.get("running") or [] if f not in hide]
    if running:
        out["running"] = running
    failed = st.get("failed") or {}
    fields = [f for f in failed.get("fields") or [] if f not in hide]
    if fields:
        out["failed"] = {**failed, "fields": fields, "error": cut_error(failed.get("error"), failed["fields"], hide)}
    return out


class FillRowReq(BaseModel):
    tableId: int
    rowId: int
    fieldIds: Optional[List[str]] = None   # omitted = every ai_fill field of the table
    force: bool = False                    # overwrite values a person typed


def _row_values(current, tid, row_id):
    import json
    from .router_baserow import get_table_data
    r = get_table_data(table_id=str(tid), limit=1, row_id=row_id,
                       pageId=None, widgetId=None, current=current)
    b = r.body
    if isinstance(b, (bytes, bytearray)):
        b = b.decode("utf-8")
    lst = json.loads(b).get("list", [])
    if not lst:
        raise HTTPException(status_code=404, detail="Row not found")
    return lst[0]


def _empty(v):
    return v is None or v == "" or (isinstance(v, list) and not v)


@router.post("/fill-row")
def fill_row(req: FillRowReq, current=Depends(get_current_user)):
    """The Recompute button. Same gates as the engine (role / kill-switch /
    budget, then the per-field ai_fill opt-in and editRoles); runs in the
    background and reports through begin()/end() like the auto trigger."""
    from .ai_gate import require_ai
    from .anthropic_client import is_configured
    from .permissions import _field_meta_fields
    from . import ai_fill_guard as _guard   # T2439 p.3 / T2441 p.3
    from .ai_common import _fetch_schema
    from . import router_ai_fill as eng
    tenant = current["tenant_id"]
    tid, row_id = int(req.tableId), int(req.rowId)
    require_table_in_tenant(tid, tenant)
    require_row_access(current, tid, [row_id])   # T2371: before the budget, not only in the read below
    require_ai(current, "fill-fields")
    _guard.rate_limit(current)
    if not is_configured():
        raise HTTPException(status_code=501, detail="AI not configured")
    meta = _field_meta_fields(tid, tenant) or {}
    enabled = {k: e["ai_fill"] for k, e in meta.items()
               if isinstance(e, dict) and isinstance(e.get("ai_fill"), dict)
               and e["ai_fill"].get("enabled") is True}
    want = [str(x) for x in (req.fieldIds or [])] or list(enabled)
    keys = [k for k in want if k in enabled]
    if not keys:
        raise HTTPException(status_code=400, detail="No AI fill field to recompute")
    blocked = _guard.unwritable_cols(current, tid)   # T2441 p.3: roleAccess AND editRoles, one set for every AI write
    unread = _guard.unreadable_cols(current, tid)
    keys = [k for k in keys if k not in blocked
            and not (_guard.group_reads(tenant, tid, {"targets": [k], "kind": str((enabled[k].get("source") or {}).get("kind") or "").strip().lower(),
                                                       "src_fid": ((enabled[k].get("source") or {}).get("field_id") or "").strip()}) & unread)]
    if not keys:
        raise HTTPException(status_code=403, detail="You cannot edit these fields")
    if running_keys(tenant, tid, row_id) & set(keys):
        return {"status": "running", "fields": keys}

    _tn, fields = _fetch_schema(tid)
    title_of = {f["id"]: f["title"] for f in fields}
    fid_of = {f["id"]: f["fid"] for f in fields}
    old = _row_values(current, tid, row_id)
    groups = {}
    for k in keys:
        src = enabled[k].get("source") or {}
        kind = str(src.get("kind") or "").strip().lower()
        sfid = (src.get("field_id") or "").strip()
        if kind == "attachment" and _empty(old.get(title_of.get(sfid))):
            raise HTTPException(status_code=422, detail="The source attachment is empty on this row")
        g = groups.setdefault(kind + "|" + (sfid if kind == "attachment" else ""),
                              {"targets": [], "kind": kind, "src_fid": sfid})
        g["targets"].append(k)
    if not req.force:
        filled = [k for k in keys if not _empty(old.get(title_of.get(k)))]
        flagged = eng._fill_prov_flags(tenant, tid, row_id, [fid_of[k] for k in filled])
        hand = [title_of[k] for k in filled if fid_of[k] not in flagged]
        if hand:
            return {"status": "confirm", "fields": hand}

    begin(tenant, tid, row_id, keys)   # the click shows at once, before the thread starts
    root = None
    try:
        from .channel_ctx import get_data_root_override
        root = get_data_root_override()
    except Exception:   # silent-ok: no override in this request -- the job uses the default root
        root = None

    def _run():
        token = None
        err = None
        try:
            if root:
                from .channel_ctx import set_data_root_override
                token = set_data_root_override(root)
            eng._recompute_job(current, tid, row_id, groups, None, force=True, settle=0)
        except Exception as e:
            err = _guard.client_error(e)
            print(f"[AI-FILL] manual recompute failed (table={tid} row={row_id}): {e}")
        finally:
            # Whatever the job did not close (a group it skipped) closes here, so
            # a spinner can never outlive its job.
            end(tenant, tid, row_id, keys, error=err)
            if token is not None:
                try:
                    from .channel_ctx import reset_data_root_override
                    reset_data_root_override(token)
                except Exception:   # silent-ok: contextvar reset in a dying daemon thread
                    pass

    threading.Thread(target=_run, daemon=True).start()
    return {"status": "scheduled", "fields": keys}
