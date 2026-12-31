# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/router_timeline.py -- T1319: move a timeline bar WITH its dependency ladder.
#
# The Timeline widget can name a link_row field that points back at the SAME
# table ("Depends on" / "Poprzednik"): each record lists its predecessors. This
# endpoint is the write side of that: shift one record by N days and carry every
# downstream record with it, in ONE operation the frontend can undo as ONE step.
#
# Why here and not in the widget: the ladder is business logic (which records
# move, by how much, in what order) and the house rule is "obliczenia biznesowe
# w Pythonie, nie w Baserow". Every write still goes through update_row_core, so
# the role gates, validate_write, audit and the SSE echo are exactly the ones a
# single-cell edit gets -- this adds a plan on top, never a second write path.
#
# Semantics (kept deliberately simple so a designer can predict them):
#   mode 'push'  -- dependents move ONLY when the root moved later (days > 0),
#                   each by the same N days, so every gap in the chain is kept.
#                   Pulling the root earlier leaves them where they are (Asana).
#   mode 'rigid' -- dependents move with the root in both directions.
# A chain is the BFS closure over successors; cycles are cut by the visited set
# and the length is capped, so a self-referencing link can never loop.
import json
import re
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse
from .deps import get_current_user
from .row_access import require_table_read   # T2443: tenant + widget + reachable, in the one order
from .permissions import gate_roles as _perm_gate_roles
from . import row_batch   # T2728
from .router_baserow_write import update_row_core
from .baserow_rows_common import _reject_hidden_write
from .validate import validate_write
from .observability.swallow import swallow

from .turn_gates import FULL_LOAD, turn
router = APIRouter()
MAX_CHAIN = 500          # records one gesture may move; a loop or a runaway graph stops here
MAX_DAYS = 3650          # T2427: ten years either way; a bigger number is a typo or an attack, never a gesture
_YMD = re.compile(r"^(\d{4})-(\d{2})-(\d{2})([\s\S]*)$")


def _row_id(r):
    v = r.get('id', r.get('Id')) if isinstance(r, dict) else None
    return int(v) if v is not None else None


def successors_of(rows, depends_key):
    """{predecessor_id: [successor_id, ...]} from title-keyed rows whose
    depends_key cell is the panel's link shape [{id, value}] (ids also accepted)."""
    succ = {}
    for r in rows or []:
        rid = _row_id(r)
        if rid is None:
            continue
        for p in (r.get(depends_key) or []):
            pid = p.get('id') if isinstance(p, dict) else p
            try:
                pid = int(pid)
            except (TypeError, ValueError):
                continue
            succ.setdefault(pid, []).append(rid)
    return succ


def dependents_closure(succ, root_id, cap=MAX_CHAIN):
    """Every record downstream of root_id, breadth-first, root excluded, each
    once. A cycle back into the chain is simply not re-entered."""
    root_id = int(root_id)
    out, seen, queue = [], {root_id}, [root_id]
    while queue:
        cur = queue.pop(0)
        for s in succ.get(cur, []):
            if s in seen:
                continue
            seen.add(s)
            out.append(s)
            queue.append(s)
            if len(out) >= cap:
                return out
    return out


def shift_ymd(raw, days):
    """Shift the DATE part of a Baserow date/datetime string by whole days and
    keep any time/zone suffix verbatim (the frontend's shiftDateString twin).
    None when the value has no leading YYYY-MM-DD."""
    import datetime as dt
    m = _YMD.match(str(raw or ''))
    if not m:
        return None
    try:
        d = dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3))) + dt.timedelta(days=int(days))
    except (ValueError, OverflowError):   # T2427: year 9999 / a huge `days` is OverflowError, not ValueError
        return None
    return d.isoformat() + m.group(4)


def plan_shift(rows, root_id, days, mode, start_key, end_key, depends_key):
    """The pure part: which dependents move and to what. Returns
    [{rowId, patch:{title: new}, old:{title: old}}] for the DEPENDENTS only
    (the root's own patch is the gesture's and comes from the caller)."""
    if mode not in ('push', 'rigid'):
        return []
    days = int(days)
    if days == 0 or (mode == 'push' and days < 0):
        return []
    by_id = {}
    for r in rows or []:
        rid = _row_id(r)
        if rid is not None:
            by_id[rid] = r
    plan = []
    for rid in dependents_closure(successors_of(rows, depends_key), root_id):
        r = by_id.get(rid)
        if not r:
            continue
        patch, old = {}, {}
        ns = shift_ymd(r.get(start_key), days)
        if ns is None:
            continue                       # an undated dependent has nothing to move
        patch[start_key] = ns
        old[start_key] = r.get(start_key)
        if end_key and r.get(end_key) not in (None, ''):
            ne = shift_ymd(r.get(end_key), days)
            if ne is not None:
                patch[end_key] = ne
                old[end_key] = r.get(end_key)
        plan.append({'rowId': rid, 'patch': patch, 'old': old})
    return plan


def check_days(days):
    """T2427: a shift outside +-MAX_DAYS is refused with 400 before anything is read."""
    if abs(int(days)) > MAX_DAYS:
        raise HTTPException(status_code=400, detail=f"days must be between -{MAX_DAYS} and {MAX_DAYS}")
    return int(days)


def check_root_patch(root_patch, start_key, end_key):
    """T2427: the gesture moves a bar, so the root's own patch may touch ONLY the
    start / end field. Any other title would be written with its preview-shaped
    old value on rollback (link / select objects are not write format)."""
    if not isinstance(root_patch, dict):
        raise HTTPException(status_code=422, detail="rootPatch must be an object")
    allowed = {k for k in (start_key, end_key) if k}
    extra = sorted(str(k) for k in root_patch if k not in allowed)
    if extra:
        raise HTTPException(status_code=422, detail="rootPatch may only change the start and end field, not: " + ", ".join(extra))
    return root_patch


def revert_applied(applied, update_fn):
    """Put every already-written row back, newest first. Catches EVERYTHING (a
    network timeout is not an HTTPException) and returns the row ids that could
    not be restored, so the message can name them instead of claiming success."""
    failed = []
    for rid, old in reversed(applied):
        try:
            update_fn(rid, old)
        except Exception:
            swallow("router_timeline.revert", row=rid)
            failed.append(rid)
    return failed


def _all_rows(tid, pageId, widgetId, current):
    # In-process call to the read core: keyword-only, EVERY parameter given
    # (check_endpoint_calls, T1158 -- an omitted one arrives as a Query object).
    from .router_baserow import get_table_data   # lazy: the hub imports the write module this file imports
    r = get_table_data(table_id=str(tid), limit=0, fields='', filters='', row_id=None, row_ids='',
                       pageId=pageId, widgetId=widgetId, offset=0, count=0, current=current)
    b = r.body
    if isinstance(b, (bytes, bytearray)):
        b = b.decode('utf-8')
    return json.loads(b).get('list', [])


@router.post("/api/baserow/tables/{table_id}/timeline-shift", dependencies=[turn(FULL_LOAD)])
def timeline_shift(table_id: str, body: dict, current=Depends(get_current_user)):
    """Body: {rowId, days, mode: 'push'|'rigid', startField, endField, dependsField,
    rootPatch: {title: value}, pageId, widgetId, dryRun}. Field names are live
    TITLES, as every row write. Applies rootPatch to the root and the planned
    shift to each dependent, in dependency order; a failure part-way reverts
    what was already written (best effort) and surfaces the error.
    Returns {changed: [{rowId, field, old, new}], dependents: n}."""
    body = body or {}
    pageId, widgetId = body.get('pageId'), body.get('widgetId')
    tid = require_table_read(current, table_id, pageId, widgetId)
    try:
        root_id = int(body['rowId'])
        days = int(body.get('days') or 0)
    except (KeyError, TypeError, ValueError):
        raise HTTPException(status_code=422, detail="rowId (int) and days (int) are required")
    days = check_days(days)
    mode = body.get('mode') or 'push'
    if mode not in ('push', 'rigid'):
        raise HTTPException(status_code=422, detail="mode must be 'push' or 'rigid'")
    start_key, end_key, dep_key = body.get('startField'), body.get('endField'), body.get('dependsField')
    if not start_key or not dep_key:
        raise HTTPException(status_code=422, detail="startField and dependsField are required")
    root_patch = check_root_patch(body.get('rootPatch') or {}, start_key, end_key)

    rows = _all_rows(tid, pageId, widgetId, current)
    by_id = {_row_id(r): r for r in rows if _row_id(r) is not None}
    root = by_id.get(root_id)
    if root is None:
        raise HTTPException(status_code=404, detail="Row not found")
    plan = plan_shift(rows, root_id, days, mode, start_key, end_key, dep_key)

    changed = []
    if root_patch:
        for k, v in root_patch.items():
            changed.append({'rowId': root_id, 'field': k, 'old': root.get(k), 'new': v})
    for step in plan:
        for k, v in step['patch'].items():
            changed.append({'rowId': step['rowId'], 'field': k, 'old': step['old'].get(k), 'new': v})
    if body.get('dryRun'):
        return JSONResponse({'changed': changed, 'dependents': len(plan), 'dryRun': True})

    # T2692: the field gate first, as on every write -- a refusal of validate_write quotes what is stored.
    _reject_hidden_write(current, pageId, widgetId, tid,
                         {k for k in (start_key, end_key) if k} | set(root_patch or {}))
    # T2427: the WHOLE plan is validated before the first write. A rule that would
    # refuse the third record (stage transition, date allowance, range) used to
    # surface only after two rows had moved; now nothing moves. validate_write
    # normalises its payload in place, so it gets copies.
    writes = ([(root_id, dict(root_patch))] if root_patch else []) + [(st['rowId'], dict(st['patch'])) for st in plan]
    for rid, patch in writes:
        verr = validate_write(tid, dict(patch), current["tenant_id"], rid, roles=_perm_gate_roles(current), current=current)
        if verr:
            raise HTTPException(status_code=422, detail=f"Reschedule refused before any change (record {rid}): {verr}")

    # T2728: the whole chain in one write (row by row it took seconds per record).
    olds = {root_id: {k: root.get(k) for k in root_patch}, **{st['rowId']: st['old'] for st in plan}}
    rows_done, _stopped = row_batch.write_rows(tid, writes, current, pageId, widgetId, whole=True)
    bad = next((r for r in rows_done if r['status'] in ('refused', 'unknown')), None)
    if bad:
        # T2427: ANY failure (a Baserow timeout is not an HTTPException) reverts.
        applied = [(r['id'], dict(olds[r['id']])) for r in rows_done if r['status'] == 'ok']
        failed = revert_applied(applied, lambda rid, old: update_row_core(tid, rid, old, current, pageId, widgetId))
        status, why = bad['code'], bad['detail']
        tail = (" Could NOT restore record(s) " + ", ".join(str(r) for r in sorted(failed)) + " -- check their dates.") if failed else ""
        unsure = [str(r['id']) for r in rows_done if r['status'] == 'unknown']
        if unsure:
            tail += " No answer came for record(s) " + ", ".join(unsure) + " -- they MAY have moved, check their dates."
        # A STRING detail on purpose: the client's error unwrapper turns a dict
        # into "[object Object]" (the T1091 symptom), and this toast is read by a person.
        raise HTTPException(status_code=status,
                            detail=f"Reschedule stopped after {len(applied)} step(s) and was reverted: {why}.{tail}" if not failed
                            else f"Reschedule stopped after {len(applied)} step(s): {why}.{tail}")
    return JSONResponse({'changed': changed, 'dependents': len(plan)})
