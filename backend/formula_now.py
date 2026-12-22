# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/formula_now.py
"""T2517: the first formula with today() / now() starts with today's date.

Baserow keeps ONE "now" per workspace (core_workspace.now), so that all formulas of a
workspace agree, and moves it only in a periodic run that finds a formula due. In a
workspace that has had no such formula for a while the value is as old as the last one
(measured: 11 days), and a new formula calculates with it until the next run, up to ten
minutes. So the value is moved just before such a formula is saved -- the same write
Baserow's own Workspace.refresh_now() does. A value younger than a minute is left alone.

Never blocks the save: without the refresh the formula is right after the next run."""

import re

from fastapi import HTTPException

from .observability.swallow import swallow
from .pg import PgError, pg_connect as _pg

_NOW_CALL = re.compile(r"\b(?:today|now)\s*\(", re.I)
_TABLE = re.compile(r"^/api/database/fields/table/(\d+)/$")
_FIELD = re.compile(r"^/api/database/fields/(\d+)/$")

_SQL = ("UPDATE core_workspace w SET now = clock_timestamp() "
        "FROM database_table t JOIN core_application a ON a.id = t.database_id "
        "WHERE a.workspace_id = w.id AND t.id = {table} "
        "AND (w.now IS NULL OR w.now < clock_timestamp() - interval '1 minute')")


def target_of(method, path, body):
    """("table" | "field", id) of a write that saves a today()/now() formula, else None."""
    if method not in ("POST", "PATCH") or not isinstance(body, dict):
        return None
    if not _NOW_CALL.search(str(body.get("formula") or "")):
        return None
    m = _TABLE.match(path)
    if m:
        return "table", int(m.group(1))
    m = _FIELD.match(path)
    return ("field", int(m.group(1))) if m else None


def refresh_before(method, path, body):
    target = target_of(method, path, body)
    if not target:
        return
    kind, oid = target
    table = "%s" if kind == "table" else "(SELECT table_id FROM database_field WHERE id = %s)"
    try:
        conn = _pg()
        try:
            cur = conn.cursor()
            cur.execute("SET LOCAL lock_timeout = '2s'")
            cur.execute(_SQL.format(table=table), (oid,))
            conn.commit()
            cur.close()
        finally:
            conn.close()
    except (PgError, HTTPException) as e:   # HTTPException: no free connection
        swallow("formula_now.refresh_before", target=kind, oid=oid, err=str(e)[:200])
