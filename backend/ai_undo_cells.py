# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/ai_undo_cells.py  (T2450)
# What the Undo of an AI Builder type change may write back, decided cell by cell.
#
# THE MISTAKE (T2417 follow-up). field.restore_type put the type back and then
# wrote the backup value into EVERY row that had one -- also rows somebody edited
# after the AI changed the type. Those edits were lost without a word.
#
# THE RULE (the same as restore_undo.py, KL-1271; this module reuses its cell
# reading, value_expr, so "the value a cell holds" means the same text in both):
#   * When the proposal reports `applied` (or `failed` with steps kept), the
#     server records, per row, the value the type change LEFT in the field
#     (panel.ai_proposal_cells) and that it did so (panel.ai_proposal_cell_sets,
#     also for 0 rows -- "recorded, nothing there" is not "never recorded").
#   * Undo asks plan() BEFORE the type goes back: a backup value is written only
#     into a cell that still holds what the change left. An edited cell is kept
#     and counted. After the type goes back the comparison is no longer possible.
#   * Kept and named instead of guessed: a field whose type was changed again
#     since, a field whose values are not cells (links, formulas), a proposal
#     applied before this recording existed -- its Undo writes NO values and says so.
# Residual, stated: the record is taken when the client REPORTS `applied`, a few
# seconds after its own type PATCH. An edit inside that window counts as "what
# the change left" and would be overwritten by an Undo.
from psycopg2 import sql

from . import sql_ident as _sid
from .restore_undo import _live_types, value_expr

CELLS = "panel.ai_proposal_cells"
SETS = "panel.ai_proposal_cell_sets"


def _conn():
    from .pg import pg_connect
    return pg_connect(_apply_snapshot=False, connect_timeout=10)


def ensure(cur):
    # DDL only when missing: plan() may run on a read-only connection (KL-1271).
    cur.execute("SELECT to_regclass('panel.ai_proposal_cells'), to_regclass('panel.ai_proposal_cell_sets')")
    row = cur.fetchone()
    if row and row[0] is not None and row[1] is not None:
        return
    cur.execute("CREATE SCHEMA IF NOT EXISTS panel")
    cur.execute(
        "CREATE TABLE IF NOT EXISTS panel.ai_proposal_cells ("
        " proposal_id text    NOT NULL,"
        " table_id    integer NOT NULL,"
        " field_id    integer NOT NULL,"
        " row_id      bigint  NOT NULL,"
        " after       text,"
        " PRIMARY KEY (proposal_id, field_id, row_id))")
    cur.execute(
        "CREATE TABLE IF NOT EXISTS panel.ai_proposal_cell_sets ("
        " proposal_id text    NOT NULL,"
        " table_id    integer NOT NULL,"
        " field_id    integer NOT NULL,"
        " after_type  text,"
        " n           integer NOT NULL DEFAULT 0,"
        " undecided   text,"
        " at          timestamptz NOT NULL DEFAULT now(),"
        " PRIMARY KEY (proposal_id, field_id))")


def targets(inverse_ops):
    """(tableId, fieldId) of every field.restore_type among stored inverses."""
    out = []
    for inv in inverse_ops or []:
        if isinstance(inv, dict) and inv.get("kind") == "field.restore_type":
            try:
                out.append((int(inv["tableId"]), int(str(inv["fieldId"]).replace("field_", ""))))
            except (KeyError, TypeError, ValueError):
                continue
    return out


def record(cur, pid, inverse_ops):
    """Write down what each type change of `pid` left in its field. Idempotent:
    a second report (applied after a timed-out first one) keeps the FIRST record,
    which is the one nearest to the change. Returns {fieldId: n | 'undecided'}."""
    ensure(cur)
    out = {}
    tg = targets(inverse_ops)
    if not tg:
        return out
    live = _live_types(cur, {t for t, _f in tg})
    for tid, fid in tg:
        cur.execute(f"SELECT 1 FROM {SETS} WHERE proposal_id=%s AND field_id=%s", (pid, fid))
        if cur.fetchone():
            continue
        ftype = (live.get(fid) or {}).get("type")
        post = value_expr(cur, "public", "l", tid, fid, ftype)
        if post is None:
            cur.execute(f"INSERT INTO {SETS} (proposal_id, table_id, field_id, after_type, n, undecided) "
                        "VALUES (%s,%s,%s,%s,0,%s)", (pid, tid, fid, ftype, "not_cells"))
            out[fid] = "not_cells"
            continue
        cur.execute(sql.SQL(
            "INSERT INTO panel.ai_proposal_cells (proposal_id, table_id, field_id, row_id, after) "
            "SELECT %s, %s, %s, l.id, {post} FROM public.{t} l WHERE NOT l.trashed "
            "ON CONFLICT DO NOTHING").format(post=post, t=sql.Identifier(_sid.tbl(tid))),
            (pid, tid, fid))
        n = int(cur.rowcount or 0)
        cur.execute(f"INSERT INTO {SETS} (proposal_id, table_id, field_id, after_type, n) "
                    "VALUES (%s,%s,%s,%s,%s)", (pid, tid, fid, ftype, n))
        out[fid] = n
    return out


def record_now(pid, inverse_ops):
    """record() on its own connection, committed. Never raises into the status
    report: a proposal whose record failed is one whose Undo writes no values
    (plan says `not_recorded`), which is the safe side."""
    if not targets(inverse_ops):
        return {}
    c = _conn()
    try:
        with c, c.cursor() as cur:
            return record(cur, pid, inverse_ops)
    finally:
        c.close()


def record_safe(pid, row):
    """record_now() for the status route. A failure costs the Undo its values
    (plan says not_recorded), never the status report."""
    try:
        record_now(pid, (row or {}).get("inverse_ops"))
    except Exception:
        from .observability.swallow import swallow
        swallow("ai_undo_cells.record", proposal=pid)


def plan_for(tenant_id, pid):
    """GET /proposals/{pid}/undo-plan: per type change of `pid`, the rows whose
    backup value goes back and how many edited cells are kept. 404 when the
    proposal is not this tenant's."""
    from fastapi import HTTPException
    from . import ai_proposals
    row = ai_proposals.get(tenant_id, pid)
    if not row:
        raise HTTPException(404, "No such proposal in this workspace")
    if not targets(row.get("inverse_ops")):
        return {"proposal_id": pid, "fields": []}
    b = ai_proposals.backup_of(tenant_id, pid) or {}
    return {"proposal_id": pid, "fields": plan_now(pid, row.get("inverse_ops"), b.get("values") or {})}


def plan(cur, pid, inverse_ops, backup_values=None):
    """Per field.restore_type of `pid`: which rows the Undo may write back.
    backup_values = the backup's {rowId: cell}; only those rows can be written.
    Returns [{tableId, fieldId, name, putBack:[rowIds], keptEdited, keptReason?}]."""
    ensure(cur)
    tg = targets(inverse_ops)
    live = _live_types(cur, {t for t, _f in tg}) if tg else {}
    have = {str(k) for k in (backup_values or {})}
    out = []
    for tid, fid in tg:
        lf = live.get(fid) or {}
        item = {"tableId": tid, "fieldId": fid, "name": lf.get("name") or str(fid),
                "putBack": [], "keptEdited": 0, "backupValues": len(have)}
        cur.execute(f"SELECT after_type, n, undecided FROM {SETS} WHERE proposal_id=%s AND field_id=%s",
                    (pid, fid))
        s = cur.fetchone()
        if not s:
            item["keptReason"] = "not_recorded"
        elif s[2]:
            item["keptReason"] = s[2]
        elif not lf or lf.get("type") != s[0]:
            item["keptReason"] = "changed_again"
            item["keptEdited"] = len(have)
        else:
            post = value_expr(cur, "public", "l", tid, fid, lf.get("type"))
            if post is None:
                item["keptReason"] = "not_cells"
            else:
                cur.execute(sql.SQL(
                    "SELECT c.row_id FROM panel.ai_proposal_cells c "
                    "JOIN public.{t} l ON l.id = c.row_id AND NOT l.trashed "
                    "WHERE c.proposal_id = %s AND c.field_id = %s "
                    "AND {post} IS NOT DISTINCT FROM c.after ORDER BY c.row_id").format(
                    t=sql.Identifier(_sid.tbl(tid)), post=post), (pid, fid))
                same = {str(r[0]) for r in cur.fetchall()}
                item["putBack"] = sorted((int(r) for r in have & same))
                item["keptEdited"] = len(have - same)
        out.append(item)
    return out


def plan_now(pid, inverse_ops, backup_values=None):
    c = _conn()
    try:
        with c, c.cursor() as cur:
            return plan(cur, pid, inverse_ops, backup_values)
    finally:
        c.close()


def tab_took_back(cur, table, tenant_id, pid, by):
    """T2578: is a `taken_back` that this row bears out? The person saying it reported how the
    apply ended, no backup was made, and the row holds fewer inverses than it has steps
    (a failed one: none), so only the tab that ran them could. Locks the row: the answer
    is about the state the update below meets."""
    cur.execute(f"SELECT status, status_by, backup IS NOT NULL, jsonb_array_length(COALESCE(inverse_ops, '[]'::jsonb)), "
                f"proposal->'ops' FROM {table} WHERE id=%s AND tenant_id=%s FOR UPDATE", (pid, tenant_id))
    r = cur.fetchone()
    if not r or r[1] != by or r[2]:
        return False
    return (r[0] == "failed" and r[3] == 0) or (r[0] == "applied" and r[3] < len(r[4] or []))


__all__ = ["record", "record_now", "record_safe", "plan", "plan_for", "plan_now", "targets", "ensure",
           "tab_took_back"]
