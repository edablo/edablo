# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/button_write.py -- T2700: the writes of one button press, many rows in one go.
#
# Row by row (read, PATCH, read again) a press on 200 selected rows outlasted the browser:
# no answer, so no Undo. Several rows of one table go through the batch writer of the
# table instead (_run_bulk_patch): one call to Baserow, all of the rows or none of them.
#
# The caller has judged every row by the rules of an ordinary edit just before. One rule
# cannot be judged ahead for many rows, because the rows of the press collide with each
# other: "unique". Such a field is written row by row.
import time

from fastapi import HTTPException

from .observability.swallow import swallow

LOOKS, PAUSE_S = 3, 1.0      # a write that gave no answer may still be on its way


def write_many(ctx, targets, right):
    """Write `targets` ([{tableId, rowId, values by title}]) under `right`. Returns
    (those written, did it stop half way). Raises when nothing was written."""
    from .link_targets import SERVER
    from . import router_baserow_write as W
    tables, done = {}, []
    for t in targets:
        tables.setdefault(int(t["tableId"]), []).append(t)
    try:
        for tid, mine in tables.items():
            if len(mine) > 1 and not _unique(tid, {k for t in mine for k in t["values"]}, ctx):
                _batch(W, ctx, tid, mine, right, done)
                continue
            for t in mine:
                W.update_row_core(tid, t["rowId"], t["values"], ctx, None, None, links=SERVER, press=right)
                done.append(t)
    except Exception:   # noqa: BLE001 -- the half that was written is reported, with its Undo
        if not done:
            raise
        swallow("button_write.write_many", rows=len(targets), written=len(done))
        return done, True
    return done, False


def _unique(table_id, titles, ctx):
    return bool(unique_titles(table_id, titles, ctx))


def unique_titles(table_id, titles, ctx):
    from .pg import pg_connect
    from .validate import _load_schema
    conn = pg_connect()
    try:
        schema = _load_schema(conn.cursor(), table_id, ctx.get("tenant_id"))
    finally:
        conn.close()
    return {t for t in titles if (schema.get(t) or {}).get("unique") or (schema.get(t) or {}).get("unique_loose")}


def _batch(W, ctx, tid, mine, right, done):
    norm = [(int(t["rowId"]), t["values"]) for t in mine]
    for rid, values in norm:
        right.require(tid, rid, values)
    cols = W._field_title_to_col(tid)
    olds = W._exact.with_junctions(tid, norm, W._pg_rows_raw(tid, [r for r, _v in norm]) or {}, cols, ctx)
    results, errors, _ok, _stopped = W._run_bulk_patch(tid, norm, olds, cols, ctx, via=right.via)
    lost = {rid for e in errors for rid in e["ids"]}
    if errors and all(_unknown(e.get("status")) for e in errors):
        other = bool(done) or len(lost) < len(norm)     # something of this press is written
        lost -= _landed(W, tid, [(r, v) for r, v in norm if r in lost], olds, cols, ctx, right, other)
        errors = errors if lost else []
    done += [t for t in mine if int(t["rowId"]) not in lost]
    if len(lost) < len(norm):
        written = [(r, v) for r, v in norm if r not in lost]
        W._bulk_patch_after_hooks(tid, written, cols, ctx)
        _tell(tid, written, olds, cols, results, ctx)
    if errors:
        raise HTTPException(status_code=W._bulk_failure_status(errors), detail=errors[0]["error"])


def _unknown(status):
    """No answer, or an error of a server on the way: the rows may be written all the same."""
    return status is None or status == 408 or status >= 500


def _landed(W, tid, norm, olds, cols, ctx, right, other):
    """T2715: the ids of the rows that are written although the call failed, read back from the
    database, with the history entry the call did not get to make. T2716: a row that already
    held the value counts too, once something of the press is known to be written."""
    from .button_press import _server
    ids = [r for r, _v in norm]
    for look in range(LOOKS):
        if look:
            time.sleep(PAUSE_S)
        now = W._exact.with_junctions(tid, norm, W._pg_rows_raw(tid, ids) or {}, cols, _server(ctx))
        hit = set()
        for rid, values in norm:
            was, has = olds.get(rid) or {}, now.get(rid) or {}
            if any(cols[k] in was and cols[k] in has and was[cols[k]] != has[cols[k]] for k in values if k in cols):
                hit.add(rid)
        if hit:
            break
    if hit or other:
        hit |= _held(norm, olds, now, cols, hit)
    for rid, values in norm:
        if rid not in hit:
            continue
        was = olds.get(rid) or {}
        try:
            W.log_change("update", tid, rid, {**{cols.get(k, k): {"old": was.get(cols.get(k, k)), "new": v} for k, v in values.items()},
                                              **right.via}, ctx)
        except Exception:   # the change stands, as in the batch writer
            swallow("button_write.landed", table_id=tid, row_id=rid)
    return hit


def _held(norm, olds, now, cols, changed):
    """The rows that did not change because they held what was to be written. The database
    stores some values in another form than the one written (a choice: its number), so the
    form is taken from a row that did change to the same value."""
    def form(v):
        return tuple(sorted(map(str, v))) if isinstance(v, list) else str(v)
    stored = {(k, form(v)): form(now[rid].get(cols[k])) for rid, values in norm if rid in changed
              for k, v in values.items() if k in cols}
    held = set()
    for rid, values in norm:
        was, has = olds.get(rid) or {}, now.get(rid) or {}
        if rid not in changed and values and all(
                k in cols and cols[k] in was and cols[k] in has and was[cols[k]] == has[cols[k]]
                and form(has[cols[k]]) == stored.get((k, form(v)), form(v)) for k, v in values.items()):
            held.add(rid)
    return held


def _tell(tid, written, olds, cols, results, ctx):
    """People newly put on a record hear of it, as after an ordinary edit."""
    from .button_press import whole_rows
    from .notify_assignee import notify_assignment_changes
    try:
        now = {int(r["id"]): r for r in results}
        # T2716: after a lost answer there is no row to tell from, so it is read.
        unread = [rid for rid, values in written if rid not in now and any(isinstance(v, list) for v in values.values())]
        if unread:
            now.update(whole_rows(tid, unread, ctx))
        for rid, values in written:
            was = {k: [{"id": i} for i in olds[rid][cols[k]]] for k, v in values.items()
                   if isinstance(v, list) and rid in olds and isinstance(olds[rid].get(cols.get(k)), list)}
            if was and rid in now:
                notify_assignment_changes(tid, rid, was, now[rid], ctx)
    except Exception:   # the change stands
        swallow("button_write.tell", table_id=tid)
