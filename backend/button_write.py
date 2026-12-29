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
from fastapi import HTTPException

from .observability.swallow import swallow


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
    from .pg import pg_connect
    from .validate import _load_schema
    conn = pg_connect()
    try:
        schema = _load_schema(conn.cursor(), table_id, ctx.get("tenant_id"))
    finally:
        conn.close()
    return any((schema.get(t) or {}).get("unique") or (schema.get(t) or {}).get("unique_loose") for t in titles)


def _batch(W, ctx, tid, mine, right, done):
    norm = [(int(t["rowId"]), t["values"]) for t in mine]
    for rid, values in norm:
        right.require(tid, rid, values)
    cols = W._field_title_to_col(tid)
    olds = W._exact.with_junctions(tid, norm, W._pg_rows_raw(tid, [r for r, _v in norm]) or {}, cols, ctx)
    results, errors, _ok, _stopped = W._run_bulk_patch(tid, norm, olds, cols, ctx, via=right.via)
    lost = {rid for e in errors for rid in e["ids"]}
    done += [t for t in mine if int(t["rowId"]) not in lost]
    if len(lost) < len(norm):
        W._bulk_patch_after_hooks(tid, [(r, v) for r, v in norm if r not in lost], cols, ctx)
        _tell(tid, norm, olds, cols, results, ctx)
    if errors:
        raise HTTPException(status_code=W._bulk_failure_status(errors), detail=errors[0]["error"])


def _tell(tid, norm, olds, cols, results, ctx):
    """People newly put on a record hear of it, as after an ordinary edit."""
    from .notify_assignee import notify_assignment_changes
    try:
        now = {int(r["id"]): r for r in results}
        for rid, values in norm:
            was = {k: [{"id": i} for i in olds[rid][cols[k]]] for k, v in values.items()
                   if isinstance(v, list) and rid in olds and isinstance(olds[rid].get(cols.get(k)), list)}
            if was and rid in now:
                notify_assignment_changes(tid, rid, was, now[rid], ctx)
    except Exception:   # the change stands
        swallow("button_write.tell", table_id=tid)
